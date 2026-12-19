"""JSON-LD document loader methods."""

import asyncio
import concurrent.futures
from copy import deepcopy
from typing import Any, Callable

import nest_asyncio
from pydid.did_url import DIDUrl
from pyld.documentloader import requests

from ...cache.base import BaseCache
from ...core.profile import Profile
from ...resolver.did_resolver import DIDResolver
from .document_downloader import StaticCacheJsonLdDownloader
from .error import LinkedDataProofException

nest_asyncio.apply()


class DocumentLoader:
    """JSON-LD document loader."""

    def __init__(self, profile: Profile, cache_ttl: int = 300) -> None:
        """Initialize new DocumentLoader instance.

        Args:
            profile (Profile): The profile
            cache_ttl (int, optional): TTL for cached documents. Defaults to 300.

        """
        self.profile = profile
        self.resolver = profile.inject(DIDResolver)
        self.cache = profile.inject_or(BaseCache)
        self.online_request_loader = requests.requests_document_loader()
        self.requests_loader = StaticCacheJsonLdDownloader().load
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.cache_ttl = cache_ttl
        self._event_loop = asyncio.get_event_loop()

    async def _load_did_document(self, did: str, options: dict):
        # Resolver expects a plain DID plus optional version resolution options from
        # the DID URL query (versionId / versionTime / versionNumber).
        from ...resolver.did_resolver import resolution_options_from_query

        resolution_options = None
        document_url = did
        version_query = ""
        plain_did = did
        if DIDUrl.is_valid(did):
            parsed = DIDUrl.parse(did)
            plain_did = parsed.did
            document_url = parsed.did
            resolution_options = resolution_options_from_query(parsed.query) or None
            if resolution_options:
                # Keep the requested query on document ids so JSON-LD framing of a
                # versioned verification method can find the historical key.
                version_query = _raw_query(did)
                document_url = did
            did = parsed.did

        did_document = await self.resolver.resolve(
            self.profile,
            did,
            resolution_options=resolution_options,
        )
        if version_query:
            did_document = _qualify_document_ids(
                deepcopy(did_document), plain_did, version_query
            )

        document = {
            "contentType": "application/ld+json",
            "contextUrl": None,
            "documentUrl": document_url,
            "document": did_document,
        }

        return document

    def _load_http_document(self, url: str, options: dict):
        document = self.requests_loader(url, options)

        return document

    # Async document loader can use await for cache and did resolver
    async def _load_async(self, url: str, options: dict):
        """Retrieve http(s) or did document."""
        # Resolve DIDs using did resolver
        if url.startswith("did:"):
            document = await self._load_did_document(url, options)
        elif url.startswith("http://") or url.startswith("https://"):
            document = self._load_http_document(url, options)
        else:
            raise LinkedDataProofException(
                "Unrecognized url format. Must start with 'did:', 'http://' or 'https://'"
            )

        return document

    async def load_document(self, url: str, options: dict):
        """Load JSON-LD document.

        Method signature conforms to PyLD document loader interface

        Document loading is processed in separate thread to deal with
        async to sync transformation.
        """
        cache_key = f"json_ld_document_resolver::{url}"

        # Try to get from cache
        if self.cache:
            document = await self.cache.get(cache_key)
            if document:
                return document

        document = await self._load_async(url, options)

        # Cache document, if cache is available
        if self.cache:
            await self.cache.set(cache_key, document, self.cache_ttl)

        return document

    def __call__(self, url: str, options: dict):
        """Load JSON-LD Document."""
        loop = self._event_loop
        coroutine = self.load_document(url, options)
        document = loop.run_until_complete(coroutine)

        return document


def _raw_query(did_url: str) -> str:
    """Return the query string, including '?', from a DID URL."""
    if "?" not in did_url:
        return ""
    query = did_url.split("?", 1)[1].split("#", 1)[0]
    return f"?{query}" if query else ""


def _qualify_id(value: str, did: str, query: str) -> str:
    """Insert a version query into a DID or DID URL for the resolved DID."""
    if value == did:
        return f"{did}{query}"
    if value.startswith(f"{did}#") or value.startswith(f"{did}/"):
        rest = value[len(did) :]
        if "#" in rest:
            path, fragment = rest.split("#", 1)
            return f"{did}{path}{query}#{fragment}"
        return f"{did}{rest}{query}"
    return value


def _qualify_document_ids(node: Any, did: str, query: str) -> Any:
    """Rewrite DID identifiers in a resolved document to include the version query."""
    if isinstance(node, dict):
        return {
            key: _qualify_document_ids(value, did, query) for key, value in node.items()
        }
    if isinstance(node, list):
        return [_qualify_document_ids(value, did, query) for value in node]
    if isinstance(node, str):
        return _qualify_id(node, did, query)
    return node


DocumentLoaderMethod = Callable[[str, dict], dict]

__all__ = ["DocumentLoaderMethod", "DocumentLoader"]
