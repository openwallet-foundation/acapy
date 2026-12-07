"""WEBVH DID Resolver.

Resolution is performed by the did_webvh library.
"""

from re import Pattern
from typing import Any, Mapping, Optional, Sequence, Text

from did_webvh.resolver import ResolutionResult, resolve_did

from ...config.injection_context import InjectionContext
from ...core.profile import Profile
from ...messaging.valid import DIDWebvh
from ..base import BaseDIDResolver, DIDNotFound, ResolverType


class WebvhDIDResolver(BaseDIDResolver):
    """WEBVH DID Resolver."""

    def __init__(self):
        """Initialize the WEBVH DID Resolver."""
        super().__init__(ResolverType.NATIVE)

    async def setup(self, context: InjectionContext):
        """Perform required setup for WEBVH DID resolution."""

    @property
    def supported_did_regex(self) -> Pattern:
        """Return supported DID regex of WEBVH DID Resolver."""
        return DIDWebvh.PATTERN

    async def _resolve(
        self,
        profile: Profile,
        did: str,
        service_accept: Optional[Sequence[Text]] = None,
        *,
        resolution_options: Optional[Mapping[str, Any]] = None,
    ) -> dict:
        """Resolve DID using WEBVH.

        Supports DID Resolution Options ``versionId``, ``versionTime``, and
        ``versionNumber`` as defined by did:webvh.
        """
        options = resolution_options or {}
        response: ResolutionResult = await resolve_did(
            did,
            version_id=options.get("versionId"),
            version_number=options.get("versionNumber"),
            version_time=options.get("versionTime"),
        )
        if response.resolution_metadata and response.resolution_metadata.get("error"):
            return response.resolution_metadata

        # did_webvh may return no document for deactivated / missing versions
        if response.document is None:
            error = (response.resolution_metadata or {}).get("error") or "notFound"
            raise DIDNotFound(
                f"Unable to resolve DID {did}" + (f" ({error})" if error else "")
            )

        # Include document_metadata if available from the resolver
        result = response.document
        if response.document_metadata:
            result["document_metadata"] = response.document_metadata

        return result
