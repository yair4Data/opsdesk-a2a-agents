# mcp-server-kit

Base for stateless MCP servers (spec 2026-07-28) over Streamable HTTP.

Interface: `ToolBackend.call(tool, arguments, episode_id) -> ToolOutcome`. Adapter included:
`adapters/grpc_backend.py` (tool name = RPC name in snake_case).

Write tools (`"write": true`) also need an `IdempotencyStore`
(`adapters/postgres_idempotency.py`, or `memory_idempotency.py` in tests).

```python
tools = load_tools(Path("tools.json"))  # name, write, scope, description, input_schema
settings = McpServerSettings(issuer=ISSUER, resource_url="http://localhost:8000/mcp")
verifier = JwtVerifier(ISSUER, JWKS_URL, settings.resource_url)  # adapters/jwt_verifier.py
app = build_app(
    "my-server", tools, backend, settings, ready, "0.1.0", verifier=verifier, idempotency=store
)
await serve(app, settings)  # /mcp, /healthz, /readyz
```

In front of a gRPC service, `GrpcMcpServer(name, version, services, tools_file).main(settings)`
does all of this (`adapters/grpc_server.py`). Pass `audit=` for one event per tool call.

Every `tools/call` must carry `_meta["opsdesk.dev/episode-id"]`; write calls also
`_meta["opsdesk.dev/idempotency-key"]`. `/mcp` needs a bearer token
carrying the tool's `scope`. Details:
[docs/components/mcp-servers.md](../../docs/components/mcp-servers.md).
