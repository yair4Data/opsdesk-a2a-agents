# mcp-server-kit

Base for stateless MCP servers (spec 2026-07-28) over Streamable HTTP.

Interface: `ToolBackend.call(tool, arguments, episode_id) -> ToolOutcome`. Adapter included:
`adapters/grpc_backend.py` (tool name = RPC name in snake_case).

Write tools (`"write": true`) also need an `IdempotencyStore`
(`adapters/postgres_idempotency.py`, or `memory_idempotency.py` in tests).

```python
tools = load_tools(Path("tools.json"))  # name, write, description, input_schema
app = build_app("my-server", tools, backend, McpServerSettings(), ready, "0.1.0", idempotency=store)
await serve(app, McpServerSettings())  # /mcp, /healthz, /readyz
```

Every `tools/call` must carry `_meta["opsdesk.dev/episode-id"]`; write calls also
`_meta["opsdesk.dev/idempotency-key"]`. No authentication yet:
don't expose a server outside a trusted network. Details:
[docs/components/mcp-servers.md](../../docs/components/mcp-servers.md).
