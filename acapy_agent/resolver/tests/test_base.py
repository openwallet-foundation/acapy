"""Test Base DID Resolver methods."""

import re
from unittest import mock

import pytest
from pydid import DIDDocument

from ..base import BaseDIDResolver, DIDMethodNotSupported, ResolverType


class ExampleDIDResolver(BaseDIDResolver):
    """Test DID Resolver."""

    def __init__(self):
        super().__init__()

    async def setup(self, context):
        pass

    @property
    def supported_did_regex(self):
        return re.compile("^did:example:[a-zA-Z0-9_.-]+$")

    async def _resolve(
        self, profile, did, accept, *, resolution_options=None
    ) -> DIDDocument:
        return DIDDocument("did:example:123")


@pytest.fixture
def native_resolver():
    resolver = ExampleDIDResolver()
    resolver.type = ResolverType.NATIVE
    yield resolver


@pytest.fixture
def non_native_resolver():
    yield ExampleDIDResolver()


@pytest.fixture
def profile():
    yield mock.MagicMock()


def test_native_on_native(native_resolver):
    assert native_resolver.native is True


def test_native_on_non_native(non_native_resolver):
    assert non_native_resolver.native is False


@pytest.mark.asyncio
async def test_supports(profile, native_resolver):
    assert not await native_resolver.supports(profile, "did:test:basdfasdfas")
    assert await native_resolver.supports(profile, "did:example:WgWxqztrNooG92RXvxSTWv")


@pytest.mark.asyncio
async def test_resolve_x(native_resolver):
    with pytest.raises(DIDMethodNotSupported) as x_did:
        await native_resolver.resolve(None, "did:nosuchmethod:xxx")
    assert "does not support DID method" in str(x_did.value)


@pytest.mark.asyncio
async def test_resolve_skips_cache_for_did_peer():
    """did:peer resolutions must not populate BaseCache (#4124)."""
    from ...cache.base import BaseCache

    class PeerDIDResolver(BaseDIDResolver):
        async def setup(self, context):
            pass

        @property
        def supported_did_regex(self):
            return re.compile("^did:peer:.*$")

        async def _resolve(self, profile, did, accept=None) -> dict:
            return {"id": did}

    cache = mock.MagicMock(spec=BaseCache)
    cache.acquire = mock.MagicMock()
    profile = mock.MagicMock()
    profile.inject_or = mock.MagicMock(return_value=cache)

    resolver = PeerDIDResolver()
    result = await resolver.resolve(profile, "did:peer:2.Ez6L...")

    assert result["id"] == "did:peer:2.Ez6L..."
    cache.acquire.assert_not_called()


@pytest.mark.asyncio
async def test_resolve_rejects_options_when_unsupported(native_resolver):
    """Resolvers must not silently ignore version options (#4307 review)."""
    from ..base import ResolutionOptionsNotSupported

    with pytest.raises(ResolutionOptionsNotSupported):
        await native_resolver.resolve(
            None,
            "did:example:WgWxqztrNooG92RXvxSTWv",
            resolution_options={"versionId": "1-abc"},
        )


@pytest.mark.asyncio
async def test_resolve_omits_options_kwarg_for_legacy_plugin_signature():
    """Plugin resolvers with the old _resolve signature must keep working."""

    class LegacyPluginResolver(BaseDIDResolver):
        async def setup(self, context):
            pass

        @property
        def supported_did_regex(self):
            return re.compile("^did:plugin:.*$")

        async def _resolve(self, profile, did, service_accept=None) -> dict:
            return {"id": did}

    profile = mock.MagicMock()
    profile.inject_or = mock.MagicMock(return_value=None)
    resolver = LegacyPluginResolver()
    assert await resolver.resolve(profile, "did:plugin:abc") == {"id": "did:plugin:abc"}


@pytest.mark.asyncio
async def test_supported_methods():
    class TestDIDResolver(BaseDIDResolver):
        async def setup(self, context):
            pass

        @property
        def supported_methods(self):
            return ["example"]

        async def _resolve(
            self, profile, did, accept, *, resolution_options=None
        ) -> DIDDocument:
            return DIDDocument("did:example:123")

    with pytest.deprecated_call():
        assert await TestDIDResolver().supports(
            profile, "did:example:WgWxqztrNooG92RXvxSTWv"
        )
