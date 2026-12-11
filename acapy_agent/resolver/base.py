"""Base Class for DID Resolvers."""

import json
import re
import warnings
from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Mapping, NamedTuple, Optional, Pattern, Sequence, Text, Union

from pydid import DID

from ..cache.base import BaseCache
from ..config.injection_context import InjectionContext
from ..core.error import BaseError
from ..core.profile import Profile


class ResolverError(BaseError):
    """Base class for resolver exceptions."""


class DIDNotFound(ResolverError):
    """Raised when DID is not found in verifiable data registry."""


class DIDMethodNotSupported(ResolverError):
    """Raised when no resolver is registered for a given did method."""


class ResolutionOptionsNotSupported(ResolverError):
    """Raised when resolution options are given to a resolver that ignores them."""


class ResolverType(Enum):
    """Resolver Type declarations."""

    NATIVE = "native"
    NON_NATIVE = "non-native"


class ResolutionMetadata(NamedTuple):
    """Resolution Metadata."""

    resolver_type: ResolverType
    resolver: str
    retrieved_time: str
    duration: int

    def serialize(self) -> dict:
        """Return serialized resolution metadata."""
        return {**self._asdict(), "resolver_type": self.resolver_type.value}


class ResolutionResult:
    """Resolution Class to pack the DID Doc and the resolution information."""

    def __init__(
        self,
        did_document: dict,
        metadata: ResolutionMetadata,
        document_metadata: Optional[dict] = None,
    ):
        """Initialize Resolution.

        Args:
            did_document: DID Document resolved
            metadata: Resolving details
            document_metadata: Metadata about the DID document

        """
        self.did_document = did_document
        self.metadata = metadata
        self.document_metadata = document_metadata or {}

    def serialize(self) -> dict:
        """Return serialized resolution result."""
        return {
            "did_document": self.did_document,
            "metadata": self.metadata.serialize(),
            "document_metadata": self.document_metadata,
        }


class BaseDIDResolver(ABC):
    """Base Class for DID Resolvers."""

    DEFAULT_TTL = 3600
    # Opt in explicitly. Built-in resolvers default to False so plugins that still
    # use the pre-options resolve/_resolve signatures are not called with the new
    # keyword, and so versionId/etc. cannot be silently ignored.
    supports_resolution_options: bool = False

    def __init__(self, type_: Optional[ResolverType] = None):
        """Initialize BaseDIDResolver.

        Args:
            type_ (Type): Type of resolver, native or non-native

        """
        self.type = type_ or ResolverType.NON_NATIVE

    @abstractmethod
    async def setup(self, context: InjectionContext):
        """Do asynchronous resolver setup."""

    @property
    def native(self):
        """Return if this resolver is native."""
        return self.type == ResolverType.NATIVE

    @property
    def supported_methods(self) -> Sequence[str]:
        """Return supported methods.

        DEPRECATED: Use supported_did_regex instead.
        """
        return []

    @property
    def supported_did_regex(self) -> Pattern:
        """Supported DID regex for matching this resolver to DIDs it can resolve.

        Override this property with a class var or similar to use regex
        matching on DIDs to determine if this resolver supports a given DID.
        """
        raise NotImplementedError(
            "supported_did_regex must be overridden by subclasses of BaseResolver "
            "to use default supports method"
        )

    async def supports(self, profile: Profile, did: str) -> bool:
        """Return if this resolver supports the given DID.

        Override this method to determine if this resolver supports a DID based
        on information other than just a regular expression; i.e. check a value
        in storage, query a resolver connection record, etc.
        """
        try:
            supported_did_regex = self.supported_did_regex
        except NotImplementedError as error:
            methods = self.supported_methods
            if not methods:
                raise error
            warnings.warn(
                "BaseResolver.supported_methods is deprecated; "
                "use supported_did_regex instead",
                DeprecationWarning,
            )

            supported_did_regex = re.compile("^did:(?:{}):.*$".format("|".join(methods)))

        return bool(supported_did_regex.match(did))

    async def resolve(
        self,
        profile: Profile,
        did: Union[str, DID],
        service_accept: Optional[Sequence[Text]] = None,
        *,
        resolution_options: Optional[Mapping[str, Any]] = None,
    ) -> dict:
        """Resolve a DID using this resolver.

        Handles caching of results. ``resolution_options`` carries DID Resolution
        Options such as versionId / versionTime / versionNumber.
        """
        if isinstance(did, DID):
            did = str(did)
        else:
            DID.validate(did)
        if not await self.supports(profile, did):
            raise DIDMethodNotSupported(
                f"{self.__class__.__name__} does not support DID method for: {did}"
            )

        # did:peer documents are static and self-contained. Caching every peer
        # DID inflates memory for wallets with many short-lived connections
        # while the storage read cost stays low (see #4124).
        skip_cache = did.startswith("did:peer:")
        options = {
            key: value
            for key, value in dict(resolution_options or {}).items()
            if value is not None
        }
        if options and not self.supports_resolution_options:
            raise ResolutionOptionsNotSupported(
                f"{type(self).__name__} does not support resolution options "
                f"{sorted(options)}"
            )

        cache_key = f"resolver::{type(self).__name__}::{did}"
        if options:
            # JSON avoids delimiter collisions between option keys/values.
            options_key = json.dumps(options, sort_keys=True, separators=(",", ":"))
            cache_key = f"{cache_key}::{options_key}"

        resolve_kwargs = {}
        if options:
            resolve_kwargs["resolution_options"] = options

        cache = profile.inject_or(BaseCache)
        if cache and not skip_cache:
            async with cache.acquire(cache_key) as entry:
                if entry.result:
                    return entry.result
                else:
                    result = await self._resolve(
                        profile, did, service_accept, **resolve_kwargs
                    )
                    await entry.set_result(result, ttl=self.DEFAULT_TTL)
                    return result

        return await self._resolve(profile, did, service_accept, **resolve_kwargs)

    @abstractmethod
    async def _resolve(
        self,
        profile: Profile,
        did: str,
        service_accept: Optional[Sequence[Text]] = None,
        *,
        resolution_options: Optional[Mapping[str, Any]] = None,
    ) -> dict:
        """Resolve a DID using this resolver."""
