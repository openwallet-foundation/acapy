from unittest import mock

import pytest
import pytest_asyncio
from did_webvh.resolver import ResolutionResult as WebvhResolutionResult

from ....core.profile import Profile
from ....messaging.valid import DIDWebvh
from ....utils.testing import create_test_profile
from ...base import DIDNotFound
from ..webvh import WebvhDIDResolver

TEST_DID = "did:webvh:Qma6mc1qZw3NqxwX6SB5GPQYzP4pGN2nXD15Jwi4bcDBKu:domain.example"


@pytest.fixture
def resolver():
    """Resolver fixture."""
    yield WebvhDIDResolver()


@pytest_asyncio.fixture
async def profile():
    """Profile fixture."""
    yield await create_test_profile()


@pytest.mark.asyncio
async def test_supported_did_regex(profile, resolver: WebvhDIDResolver):
    """Test the supported_did_regex."""
    assert resolver.supported_did_regex == DIDWebvh.PATTERN
    assert await resolver.supports(
        profile,
        TEST_DID,
    )


@pytest.mark.asyncio
async def test_resolve(resolver: WebvhDIDResolver, profile: Profile):
    """Test resolve method against a non-existent example DID."""
    with pytest.raises(DIDNotFound):
        await resolver.resolve(profile, TEST_DID)


@pytest.mark.asyncio
async def test_resolve_with_document_metadata(
    resolver: WebvhDIDResolver, profile: Profile
):
    """Test that resolve includes document_metadata when returned by did_webvh."""
    # Mock the resolve_did to return a result with document_metadata
    mock_doc = {"id": TEST_DID, "verificationMethod": []}
    mock_doc_metadata = {"created": "2024-01-01", "updated": "2024-01-02"}
    mock_result = mock.Mock(spec=WebvhResolutionResult)
    mock_result.document = mock_doc
    mock_result.document_metadata = mock_doc_metadata
    mock_result.resolution_metadata = {}

    with mock.patch(
        "acapy_agent.resolver.default.webvh.resolve_did", return_value=mock_result
    ):
        result = await resolver._resolve(profile, TEST_DID)

        # Verify document_metadata was included in the result
        assert "document_metadata" in result
        assert result["document_metadata"] == mock_doc_metadata


@pytest.mark.asyncio
async def test_resolve_without_document_metadata(
    resolver: WebvhDIDResolver, profile: Profile
):
    """Test that resolve works when document_metadata is not returned."""
    # Mock the resolve_did to return a result without document_metadata
    mock_doc = {"id": TEST_DID, "verificationMethod": []}
    mock_result = mock.Mock(spec=WebvhResolutionResult)
    mock_result.document = mock_doc
    mock_result.document_metadata = None  # No document_metadata
    mock_result.resolution_metadata = {}

    with mock.patch(
        "acapy_agent.resolver.default.webvh.resolve_did", return_value=mock_result
    ):
        result = await resolver._resolve(profile, TEST_DID)

        # Verify document_metadata was not added when not present
        assert "document_metadata" not in result
        assert result == mock_doc


@pytest.mark.asyncio
async def test_resolve_with_empty_document_metadata(
    resolver: WebvhDIDResolver, profile: Profile
):
    """Test that resolve handles empty document_metadata dict."""
    # Mock the resolve_did to return a result with empty document_metadata
    mock_doc = {"id": TEST_DID, "verificationMethod": []}
    mock_result = mock.Mock(spec=WebvhResolutionResult)
    mock_result.document = mock_doc
    mock_result.document_metadata = {}  # Empty dict is truthy but empty
    mock_result.resolution_metadata = {}

    with mock.patch(
        "acapy_agent.resolver.default.webvh.resolve_did", return_value=mock_result
    ):
        result = await resolver._resolve(profile, TEST_DID)

        # Empty dict {} is falsy in Python boolean context, so it won't be added
        assert "document_metadata" not in result


@pytest.mark.asyncio
async def test_resolve_passes_version_options(
    resolver: WebvhDIDResolver, profile: Profile
):
    """versionId / versionTime / versionNumber are forwarded to did_webvh."""
    mock_doc = {"id": TEST_DID, "verificationMethod": []}
    mock_result = mock.Mock(spec=WebvhResolutionResult)
    mock_result.document = mock_doc
    mock_result.document_metadata = {"versionId": "1-abc"}
    mock_result.resolution_metadata = {}

    with mock.patch(
        "acapy_agent.resolver.default.webvh.resolve_did",
        new=mock.AsyncMock(return_value=mock_result),
    ) as mock_resolve:
        result = await resolver._resolve(
            profile,
            TEST_DID,
            resolution_options={
                "versionId": "1-abc",
                "versionNumber": "2",
                "versionTime": "2024-01-15T12:00:00Z",
            },
        )

    mock_resolve.assert_awaited_once_with(
        TEST_DID,
        version_id="1-abc",
        version_number="2",
        version_time="2024-01-15T12:00:00Z",
    )
    assert result["document_metadata"]["versionId"] == "1-abc"


@pytest.mark.asyncio
async def test_resolve_none_document_raises_not_found(
    resolver: WebvhDIDResolver, profile: Profile
):
    """Deactivated / missing versions with no document raise DIDNotFound."""
    mock_result = mock.Mock(spec=WebvhResolutionResult)
    mock_result.document = None
    mock_result.document_metadata = None
    mock_result.resolution_metadata = {}

    with mock.patch(
        "acapy_agent.resolver.default.webvh.resolve_did",
        new=mock.AsyncMock(return_value=mock_result),
    ):
        with pytest.raises(DIDNotFound):
            await resolver._resolve(profile, TEST_DID)


@pytest.mark.asyncio
async def test_resolve_error_metadata_raises_not_found(
    resolver: WebvhDIDResolver, profile: Profile
):
    """did_webvh error metadata must not be returned/cached as a document."""
    mock_result = mock.Mock(spec=WebvhResolutionResult)
    mock_result.document = None
    mock_result.document_metadata = None
    mock_result.resolution_metadata = {"error": "notFound"}

    with mock.patch(
        "acapy_agent.resolver.default.webvh.resolve_did",
        new=mock.AsyncMock(return_value=mock_result),
    ):
        with pytest.raises(DIDNotFound):
            await resolver._resolve(profile, TEST_DID)


@pytest.mark.asyncio
async def test_webvh_supports_resolution_options(resolver: WebvhDIDResolver):
    assert resolver.supports_resolution_options is True
