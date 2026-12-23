# Porting mcp-server-kit

- **Implement:** `ToolBackend` (or use `GrpcToolBackend` if your RPCs follow its convention),
  and a `ready` check.
- **Provide:** a `tools.json` list of `name`, `write`, `description`, `input_schema`.
- **For write tools:** an `IdempotencyStore`; `PostgresIdempotencyStore` creates its own table
  (`create_schema()` before serving).
- **Settings:** `McpServerSettings` (`host`, `port`); subclass it for your env prefix.
- **Known coupling:** the `_meta` key `opsdesk.dev/episode-id` is required on every call, `opsdesk.dev/idempotency-key` on writes;
  `GrpcToolBackend` expects `episode_id`, `result_json` and the `opsdesk-tool-error` trailer.
