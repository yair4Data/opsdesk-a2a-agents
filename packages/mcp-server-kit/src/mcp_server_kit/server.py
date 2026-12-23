"""A stateless MCP server over Streamable HTTP: fixed tool list, calls go to a `ToolBackend`.

Nothing about a client is kept between requests, so any replica can answer any request.
What a call needs beyond its arguments travels with it in `params._meta`.
"""

import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

import jsonschema
import mcp_types as types
import uvicorn
from mcp.server.lowlevel import Server
from mcp.shared.exceptions import MCPError
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route

# Set by the caller (the agent runtime), never by the model: it is not a tool argument.
EPISODE_ID_META = "opsdesk.dev/episode-id"


class ToolSpec(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]


class ToolOutcome(BaseModel):
    """What the agent sees. `is_error` means the tool said no, not that the platform failed."""

    text: str
    is_error: bool = False


class ToolBackend(Protocol):
    async def call(
        self, tool: str, arguments: Mapping[str, Any], episode_id: str
    ) -> ToolOutcome: ...


class McpServerSettings(BaseSettings):
    # Prefixed, so a shell's stray HOST can't bind an unauthenticated server publicly.
    model_config = SettingsConfigDict(env_prefix="MCP_SERVER_", env_ignore_empty=True)

    host: str = "127.0.0.1"
    port: int = 8000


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


def build_app(
    name: str,
    tools: Sequence[ToolSpec],
    backend: ToolBackend,
    settings: McpServerSettings,
    ready: Callable[[], Awaitable[bool]],
    version: str,
) -> Starlette:
    """The ASGI app: MCP on `/mcp`, `/healthz` (liveness) and `/readyz` (readiness)."""
    by_name = {t.name: t for t in tools}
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
        episode_id = (params.meta or {}).get(EPISODE_ID_META)
        if not isinstance(episode_id, str) or not episode_id:
            raise MCPError(types.INVALID_PARAMS, f"_meta[{EPISODE_ID_META!r}] is required")
        try:
            episode_id.encode()
        except UnicodeEncodeError:  # the caller's mistake, so not a tool result
            raise MCPError(
                types.INVALID_PARAMS, f"_meta[{EPISODE_ID_META!r}] is not valid text"
            ) from None
        arguments = params.arguments or {}
        if reason := _invalid(tool, arguments):
            outcome = ToolOutcome(text=f"Error: {reason}", is_error=True)
        else:
            outcome = await backend.call(tool.name, arguments, episode_id)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=outcome.text)],
            is_error=outcome.is_error,
        )

    async def healthz(request: Request) -> PlainTextResponse:
        return PlainTextResponse("ok")

    async def readyz(request: Request) -> PlainTextResponse:
        if await ready():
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
        custom_starlette_routes=[Route("/healthz", healthz), Route("/readyz", readyz)],
    )


async def serve(app: Starlette, settings: McpServerSettings) -> None:
    await uvicorn.Server(uvicorn.Config(app, host=settings.host, port=settings.port)).serve()
