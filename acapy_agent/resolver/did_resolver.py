"""the did resolver.

responsible for keeping track of all resolvers. more importantly
retrieving did's from different sources provided by the method type.
"""

import asyncio
import logging
from datetime import datetime, timezone
from itertools import chain
from typing import Any, List, Mapping, Optional, Sequence, Text, Tuple, Union

import pydid
from pydid import DID, DIDError, DIDUrl, Resource, VerificationMethod
from pydid.doc.doc import BaseDIDDocument, IDNotFoundError

from ..core.profile import Profile
from .base import (
    BaseDIDResolver,
    DIDMethodNotSupported,
    DIDNotFound,
    ResolutionMetadata,
    ResolutionOptionsNotSupported,
    ResolutionResult,
    ResolverError,
)

LOGGER = logging.getLogger(__name__)

# DID Resolution Options that select a historical document version (DID Core / did:webvh).
VERSION_RESOLUTION_OPTION_KEYS = ("versionId", "versionTime", "versionNumber")


def resolution_options_from_query(
    query: Optional[Mapping[str, Any]],
) -> dict:
    """Extract supported version options from a DID URL query mapping."""
    if not query:
        return {}
    return {key: query[key] for key in VERSION_RESOLUTION_OPTION_KEYS if key in query}


def query_without_version_options(query: Optional[Mapping[str, Any]]) -> str:
    """Return a DID URL query string with version selectors removed."""
    if not query:
        return ""
    kept = [
        (key, value)
        for key, value in query.items()
        if key not in VERSION_RESOLUTION_OPTION_KEYS and value is not None
    ]
    if not kept:
        return ""
    from urllib.parse import urlencode

    return "?" + urlencode(kept, doseq=True)


class DIDResolver:
    """did resolver singleton."""

    DEFAULT_TIMEOUT = 30

    def __init__(self, resolvers: Optional[List[BaseDIDResolver]] = None):
        """Create DID Resolver."""
        self.resolvers = resolvers or []

    def register_resolver(self, resolver: BaseDIDResolver):
        """Register a new resolver."""
        self.resolvers.append(resolver)

    async def _resolve(
        self,
        profile: Profile,
        did: Union[str, DID],
        service_accept: Optional[Sequence[Text]] = None,
        *,
        timeout: Optional[int] = None,
        resolution_options: Optional[Mapping[str, Any]] = None,
    ) -> Tuple[BaseDIDResolver, dict]:
        """Retrieve doc and return with resolver.

        This private method enables the public resolve and resolve_with_metadata
        methods to share the same logic.
        """
        if isinstance(did, DID):
            did = str(did)
        else:
            DID.validate(did)

        options = {
            key: value
            for key, value in dict(resolution_options or {}).items()
            if value is not None
        }
        options_unsupported = False
        for resolver in await self._match_did_to_resolver(profile, did):
            # Only pass resolution_options when present and the resolver opts in.
            # Otherwise plugin resolvers with the old resolve/_resolve signature
            # raise TypeError and break connections / VC verification / did-rotate.
            if options and not getattr(resolver, "supports_resolution_options", False):
                LOGGER.debug(
                    "Skipping resolver %s; resolution options not supported", resolver
                )
                options_unsupported = True
                continue
            resolve_kwargs = {"resolution_options": options} if options else {}
            try:
                LOGGER.debug("Resolving DID %s with %s", did, resolver)
                document = await asyncio.wait_for(
                    resolver.resolve(
                        profile,
                        did,
                        service_accept,
                        **resolve_kwargs,
                    ),
                    timeout if timeout is not None else self.DEFAULT_TIMEOUT,
                )
                LOGGER.debug("Resolved DID %s with %s: %s", did, resolver, document)
                return resolver, document
            except DIDNotFound:
                LOGGER.debug("DID %s not found by resolver %s", did, resolver)

        if options_unsupported:
            raise ResolutionOptionsNotSupported(
                f"No resolver for DID {did} supports the requested resolution options "
                f"{sorted(options)}"
            )
        raise DIDNotFound(f"DID {did} could not be resolved")

    async def resolve(
        self,
        profile: Profile,
        did: Union[str, DID],
        service_accept: Optional[Sequence[Text]] = None,
        *,
        timeout: Optional[int] = None,
        resolution_options: Optional[Mapping[str, Any]] = None,
    ) -> dict:
        """Resolve a DID."""
        _, doc = await self._resolve(
            profile,
            did,
            service_accept,
            timeout=timeout,
            resolution_options=resolution_options,
        )
        return doc

    async def resolve_with_metadata(
        self,
        profile: Profile,
        did: Union[str, DID],
        *,
        timeout: Optional[int] = None,
        resolution_options: Optional[Mapping[str, Any]] = None,
    ) -> ResolutionResult:
        """Resolve a DID and return the ResolutionResult."""
        resolution_start_time = datetime.now(tz=timezone.utc)

        resolver, doc = await self._resolve(
            profile, did, timeout=timeout, resolution_options=resolution_options
        )

        time_now = datetime.now(tz=timezone.utc)
        duration = int((time_now - resolution_start_time).total_seconds() * 1000)
        retrieved_time = time_now.strftime("%Y-%m-%dT%H:%M:%SZ")
        resolver_metadata = ResolutionMetadata(
            resolver.type, type(resolver).__qualname__, retrieved_time, duration
        )

        # Extract document_metadata if present in the response
        document_metadata = {}
        if isinstance(doc, dict) and "document_metadata" in doc:
            document_metadata = doc.pop("document_metadata")

        return ResolutionResult(doc, resolver_metadata, document_metadata)

    async def _match_did_to_resolver(
        self, profile: Profile, did: str
    ) -> Sequence[BaseDIDResolver]:
        """Generate supported DID Resolvers.

        Native resolvers are yielded first, in registered order followed by
        non-native resolvers in registered order.
        """
        valid_resolvers = [
            resolver
            for resolver in self.resolvers
            if await resolver.supports(profile, did)
        ]
        LOGGER.debug("Valid resolvers for DID %s: %s", did, valid_resolvers)
        native_resolvers = filter(lambda resolver: resolver.native, valid_resolvers)
        non_native_resolvers = filter(
            lambda resolver: not resolver.native, valid_resolvers
        )
        resolvers = list(chain(native_resolvers, non_native_resolvers))
        if not resolvers:
            raise DIDMethodNotSupported(f'No resolver supporting DID "{did}" loaded')
        return resolvers

    async def dereference(
        self,
        profile: Profile,
        did_url: str,
        *,
        document: Optional[BaseDIDDocument] = None,
    ) -> Resource:
        """Dereference a DID URL to its corresponding DID Doc object."""
        try:
            parsed = DIDUrl.parse(did_url)
            if not parsed.did and not document:
                raise ValueError("Invalid DID URL")
        except DIDError as err:
            raise ResolverError(
                "Failed to parse DID URL from {}".format(did_url)
            ) from err

        if document and parsed.did and parsed.did != document.id:
            document = None

        resolution_options = resolution_options_from_query(parsed.query)
        # A supplied document is the latest unless the URL asks for a version.
        if resolution_options:
            document = None
        if not document:
            doc_dict = await self.resolve(
                profile,
                parsed.did,
                resolution_options=resolution_options or None,
            )
            document = pydid.deserialize_document(doc_dict)

        # Version query params select the document; they are not part of verification
        # method ids inside that document. Keep any other query parameters.
        lookup = parsed
        if resolution_options and parsed.did:
            query = query_without_version_options(parsed.query)
            path = parsed.path or ""
            fragment = f"#{parsed.fragment}" if parsed.fragment else ""
            lookup = DIDUrl.parse(f"{parsed.did}{path}{query}{fragment}")

        try:
            return document.dereference(lookup)
        except IDNotFoundError as error:
            raise ResolverError(
                "Failed to dereference DID URL: {}".format(error)
            ) from error

    async def dereference_verification_method(
        self,
        profile: Profile,
        did_url: str,
        *,
        document: Optional[BaseDIDDocument] = None,
    ) -> VerificationMethod:
        """Dereference a DID URL to a verification method."""
        dereferenced = await self.dereference(profile, did_url, document=document)
        if isinstance(dereferenced, VerificationMethod):
            return dereferenced
        raise ValueError("DID URL does not dereference to a verification method")
