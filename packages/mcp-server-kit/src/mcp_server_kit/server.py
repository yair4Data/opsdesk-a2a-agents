"""A stateless MCP server over Streamable HTTP: fixed tool list, calls go to a `ToolBackend`.

Nothing about a client is kept between requests, so any replica can answer any request.
What a call needs beyond its arguments travels with it in `params._meta`.
"""

import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

import anyio
import jsonschema
import mcp_types as types
import uvicorn
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.lowlevel import Server
from mcp.shared.exceptions import MCPError
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from mcp_server_kit.audit import AuditEvent, AuditHook, AuditOutcome, hash_arguments
from mcp_server_kit.idempotency import IdempotencyStore, ToolOutcome, run_once

# Set by the caller (the agent runtime), never by the model: it is not a tool argument.
EPISODE_ID_META = "opsdesk.dev/episode-id"
# Also the caller's: one key per intended write, reused only to retry that same write.
IDEMPOTENCY_KEY_META = "opsdesk.dev/idempotency-key"
# On a result: the call was refused before the tool ran, so no state changed.
REJECTED_META = "opsdesk.dev/rejected"
_MAX_META_LENGTH = 200


class ToolSpec(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]
    write: bool  # changes state: needs an idempotency key. No default, so none is missed
    scope: str  # the token must carry it to call the tool. No default, for the same reason


class ToolBackend(Protocol):
    async def call(
        self, tool: str, arguments: Mapping[str, Any], episode_id: str
    ) -> ToolOutcome: ...


class McpServerSettings(BaseSettings):
    # Prefixed, so a shell's stray HOST can't bind an unauthenticated server publicly.
    model_config = SettingsConfigDict(env_prefix="MCP_SERVER_", env_ignore_empty=True)

    host: str = "127.0.0.1"
    port: int = 8000
    # Read from DATABASE_URL, whatever the prefix; needed by servers with write tools.
    database_url: SecretStr | None = Field(None, validation_alias="DATABASE_URL")
    # OAuth: who issues tokens, where its signing keys are, and this server's own URL
    # (the audience a token must carry). Required when a TokenVerifier is used.
    issuer: str | None = None
    jwks_url: str | None = None
    resource_url: str | None = None


def load_tools(path: Path) -> list[ToolSpec]:
    return [ToolSpec.model_validate(t) for t in json.loads(path.read_text())]


def _invalid(tool: ToolSpec, arguments: Mapping[str, Any]) -> str | None:
    """Why the arguments don't fit the tool's schema, or None. Unknown names are rejected."""
    unknown = sorted(set(arguments) - set(tool.input_schema.get("properties", {})))
    if unknown:
        return f"unexpected arguments: {', '.join(unknown)}"
    try:
        jsonschema.validate(dict(arguments), tool.input_schema)
    except jsonschema.ValidationError as e:
        return str(e.message)
    return None


def _loggable(value: object) -> str | None:
    """An id as sent, cut short: the audit event must exist even when the id is invalid."""
    return None if value is None else ascii(value)[1:-1][:_MAX_META_LENGTH]


def _meta_id(meta: Mapping[str, Any], name: str) -> str:
    """A required id from `_meta`: short printable text, safe to store."""
    value = meta.get(name)
    if not isinstance(value, str) or not value:
        raise MCPError(types.INVALID_PARAMS, f"_meta[{name!r}] is required")
    # printable rules out NUL and lone surrogates, which the database and protobuf refuse
    if not value.isprintable() or len(value) > _MAX_META_LENGTH:
        raise MCPError(types.INVALID_PARAMS, f"_meta[{name!r}] is not a valid id")
    return value


def build_app(
    name: str,
    tools: Sequence[ToolSpec],
    backend: ToolBackend,
    settings: McpServerSettings,
    ready: Callable[[], Awaitable[bool]],
    version: str,
    *,
    verifier: TokenVerifier | None,
    idempotency: IdempotencyStore | None = None,
    audit: AuditHook | None = None,
) -> Starlette:
    """The ASGI app: MCP on `/mcp`, `/healthz` (liveness) and `/readyz` (readiness).

    With a `verifier`, `/mcp` needs a bearer token and each tool its scope. `None` turns
    authentication off and has no default, so it is never off by accident.
    """
    by_name = {t.name: t for t in tools}
    if idempotency is None and any(t.write for t in tools):
        raise ValueError("write tools need an IdempotencyStore")
    auth = None
    if verifier is not None:
        if settings.issuer is None or settings.resource_url is None:
            raise ValueError("authentication needs the issuer and resource_url settings")
        auth = AuthSettings.model_validate(
            {
                "issuer_url": settings.issuer,
                "resource_server_url": settings.resource_url,
                "scopes_supported": sorted({t.scope for t in tools}),
                "validate_token_resource": False,  # the verifier checks the audience itself
            }
        )
    listing = types.ListToolsResult(
        tools=[
            types.Tool(name=t.name, description=t.description, input_schema=t.input_schema)
            for t in tools
        ]
    )

    async def list_tools(ctx: Any, params: types.PaginatedRequestParams | None) -> Any:
        return listing

    async def call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        tool = by_name.get(params.name)
        if tool is None:
            raise MCPError(types.INVALID_PARAMS, f"unknown tool {params.name!r}")
        ended = AuditOutcome.FAILED  # unless something below says otherwise
        try:
            outcome = await execute(tool, params)
            if outcome.rejected:
                ended = AuditOutcome.REJECTED
            else:
                ended = AuditOutcome.TOOL_ERROR if outcome.is_error else AuditOutcome.OK
        except MCPError as e:
            if e.code == types.INVALID_REQUEST:
                ended = AuditOutcome.DENIED
            elif e.code == types.INVALID_PARAMS:
                ended = AuditOutcome.REJECTED
            raise
        finally:
            if audit is not None:
                # Shielded: a caller that hangs up can't keep its call out of the audit trail.
                with anyio.CancelScope(shield=True):
                    await audit.record(audit_event(tool, params, ended))
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=outcome.text)],
            is_error=outcome.is_error,
            _meta={REJECTED_META: True} if outcome.rejected else None,
        )

    def audit_event(
        tool: ToolSpec, params: types.CallToolRequestParams, ended: AuditOutcome
    ) -> AuditEvent:
        token = get_access_token() if verifier is not None else None
        meta = params.meta or {}
        return AuditEvent(
            server=name,
            tool=tool.name,
            scope=tool.scope,
            client_id=token.client_id if token else None,
            subject=token.subject if token else None,
            episode_id=_loggable(meta.get(EPISODE_ID_META)),
            idempotency_key=_loggable(meta.get(IDEMPOTENCY_KEY_META)),
            arguments_sha256=hash_arguments(tool.name, params.arguments or {}),
            outcome=ended,
        )

    async def execute(tool: ToolSpec, params: types.CallToolRequestParams) -> ToolOutcome:
        if verifier is not None:
            # Before anything else: a refused caller claims no idempotency key.
            token = get_access_token()
            if token is None or tool.scope not in token.scopes:
                raise MCPError(types.INVALID_REQUEST, f"insufficient scope: needs {tool.scope}")
        meta = params.meta or {}
        episode_id = _meta_id(meta, EPISODE_ID_META)
        key = _meta_id(meta, IDEMPOTENCY_KEY_META) if tool.write else None
        arguments = params.arguments or {}
        if reason := _invalid(tool, arguments):
            return ToolOutcome(text=f"Error: {reason}", is_error=True, rejected=True)
        if key is None or idempotency is None:  # a read
            return await backend.call(tool.name, arguments, episode_id)
        return await run_once(
            idempotency,
            episode_id,
            key,
            tool.name,
            arguments,
            lambda: backend.call(tool.name, arguments, episode_id),
        )

    async def healthz(request: Request) -> PlainTextResponse:
        return PlainTextResponse("ok")

    async def readyz(request: Request) -> PlainTextResponse:
        if await ready() and (idempotency is None or await idempotency.ping()):
            return PlainTextResponse("ok")
        return PlainTextResponse("not ready", status_code=503)

    server: Server[Any] = Server(
        name, version=version, on_list_tools=list_tools, on_call_tool=call_tool
    )
    return server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        # On a loopback host the SDK also turns on DNS-rebinding protection.
        host=settings.host,
        auth=auth,
        token_verifier=verifier,
        custom_starlette_routes=[Route("/healthz", healthz), Route("/readyz", readyz)],
    )


async def serve(app: Starlette, settings: McpServerSettings) -> None:
    await uvicorn.Server(uvicorn.Config(app, host=settings.host, port=settings.port)).serve()
