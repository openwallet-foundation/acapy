"""Tests for DID document loading used by JSON-LD proofs."""

import pytest
from pyld import jsonld

from acapy_agent.resolver.did_resolver import DIDResolver
from acapy_agent.resolver.tests import DOC
from acapy_agent.resolver.tests.test_did_resolver import MockResolver
from acapy_agent.utils.testing import create_test_profile
from acapy_agent.vc.ld_proofs.document_loader import DocumentLoader


@pytest.mark.asyncio
async def test_versioned_verification_method_can_be_framed():
    """A versioned verification method id must match the historical document."""
    profile = await create_test_profile()
    mock = MockResolver(
        ["example"],
        DOC,
        supports_resolution_options=True,
    )
    profile.context.injector.bind_instance(DIDResolver, DIDResolver([mock]))
    loader = DocumentLoader(profile)

    verification_method = "did:example:1234abcd?versionId=1-abc#4"
    loaded = await loader.load_document(verification_method, {})

    assert mock.last_resolution_options == {"versionId": "1-abc"}
    assert loaded["documentUrl"] == verification_method
    assert loaded["document"]["verificationMethod"][0]["id"] == verification_method

    framed = jsonld.frame(
        verification_method,
        {
            "@context": "https://w3id.org/security/v2",
            "@embed": "@always",
            "id": verification_method,
        },
        options={"documentLoader": loader, "base": None},
    )
    assert framed["id"] == verification_method
    assert framed["type"] == "RsaVerificationKey2018"


@pytest.mark.asyncio
async def test_unversioned_did_url_keeps_plain_document_ids():
    profile = await create_test_profile()
    mock = MockResolver(["example"], DOC)
    profile.context.injector.bind_instance(DIDResolver, DIDResolver([mock]))
    loader = DocumentLoader(profile)

    loaded = await loader.load_document("did:example:1234abcd#4", {})

    assert loaded["documentUrl"] == "did:example:1234abcd"
    assert loaded["document"]["id"] == "did:example:1234abcd"
    assert loaded["document"]["verificationMethod"][0]["id"] == "did:example:1234abcd#4"
