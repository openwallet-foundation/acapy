"""Resolve did document admin routes."""

from aiohttp import web
from aiohttp_apispec import docs, match_info_schema, querystring_schema, response_schema
from marshmallow import fields, validate
from pydid.common import DID_PATTERN

from ..admin.decorators.auth import tenant_authentication
from ..admin.request_context import AdminRequestContext
from ..messaging.models.openapi import OpenAPISchema
from .base import (
    DIDMethodNotSupported,
    DIDNotFound,
    ResolutionOptionsNotSupported,
    ResolutionResult,
    ResolverError,
)
from .did_resolver import DIDResolver


class ResolutionResultSchema(OpenAPISchema):
    """Result schema for did document query."""

    did_document = fields.Dict(required=True, metadata={"description": "DID Document"})
    metadata = fields.Dict(required=True, metadata={"description": "Resolution metadata"})
    document_metadata = fields.Dict(
        required=True, metadata={"description": "DID Document metadata"}
    )


class W3cDID(validate.Regexp):
    """Validate value against w3c DID."""

    EXAMPLE = "did:ted:WgWxqztrNooG92RXvxSTWv"
    PATTERN = DID_PATTERN

    def __init__(self):
        """Initialize the instance."""
        super().__init__(
            W3cDID.PATTERN,
            error="Value {input} is not a w3c decentralized identifier (DID)",
        )


class DIDMatchInfoSchema(OpenAPISchema):
    """Path parameters and validators for request taking DID."""

    did = fields.Str(
        required=True,
        validate=W3cDID(),
        metadata={"description": "DID", "example": W3cDID.EXAMPLE},
    )


class ResolveDIDQueryStringSchema(OpenAPISchema):
    """DID Resolution Options accepted as query parameters.

    Per DID Core / did:webvh these select a historical version of the document.
    Kept as HTTP query parameters so the DID path still matches ``DID_PATTERN``.
    """

    versionId = fields.Str(
        required=False,
        metadata={
            "description": "Resolve a specific DID document version by version id",
            "example": "1-QmQq6Kg4ZZ1p49id",
        },
    )
    versionTime = fields.Str(
        required=False,
        metadata={
            "description": "Resolve the DID document as of this version time (ISO-8601)",
            "example": "2024-01-15T12:00:00Z",
        },
    )
    versionNumber = fields.Str(
        required=False,
        metadata={
            "description": "Resolve a specific DID document version by version number",
            "example": "3",
        },
    )


def _resolution_options_from_query(query) -> dict:
    """Build resolution_options mapping from request query parameters."""
    options = {}
    if version_id := query.get("versionId"):
        options["versionId"] = version_id
    if version_time := query.get("versionTime"):
        options["versionTime"] = version_time
    if version_number := query.get("versionNumber"):
        options["versionNumber"] = version_number
    return options


@docs(tags=["resolver"], summary="Retrieve doc for requested did")
@match_info_schema(DIDMatchInfoSchema())
@querystring_schema(ResolveDIDQueryStringSchema())
@response_schema(ResolutionResultSchema(), 200)
@tenant_authentication
async def resolve_did(request: web.Request):
    """Retrieve a did document."""
    context: AdminRequestContext = request["context"]

    did = request.match_info["did"]
    resolution_options = _resolution_options_from_query(request.query)
    try:
        async with context.profile.session() as session:
            resolver = session.inject(DIDResolver)
        result: ResolutionResult = await resolver.resolve_with_metadata(
            context.profile,
            did,
            resolution_options=resolution_options or None,
        )
    except DIDNotFound as err:
        raise web.HTTPNotFound(reason=err.roll_up) from err
    except DIDMethodNotSupported as err:
        raise web.HTTPNotImplemented(reason=err.roll_up) from err
    except ResolutionOptionsNotSupported as err:
        raise web.HTTPBadRequest(reason=err.roll_up) from err
    except ResolverError as err:
        raise web.HTTPInternalServerError(reason=err.roll_up) from err
    return web.json_response(result.serialize())


async def register(app: web.Application):
    """Register routes."""
    app.add_routes(
        [
            web.get(
                "/resolver/resolve/{did}",
                resolve_did,
                allow_head=False,
            ),
        ]
    )


def post_process_routes(app: web.Application):
    """Amend swagger API."""
    # Add top-level tags description
    if "tags" not in app._state["swagger_dict"]:
        app._state["swagger_dict"]["tags"] = []
    app._state["swagger_dict"]["tags"].append(
        {
            "name": "resolver",
            "description": "did resolver interface.",
            "externalDocs": {
                "description": "DID Resolution Specification",
                "url": "https://www.w3.org/TR/did-core/#resolution",
            },
        }
    )
