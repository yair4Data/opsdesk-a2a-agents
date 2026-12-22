# Porting mcp-server-kit

- **Implement:** `ToolBackend` (or use `GrpcToolBackend` if your RPCs follow its convention),
  and a `ready` check.
- **Provide:** a `tools.json` list of `name`, `description`, `input_schema`.
- **Settings:** `McpServerSettings` (`host`, `port`); subclass it for your env prefix.
- **Known coupling:** the `_meta` key `opsdesk.dev/episode-id` is required on every call;
  `GrpcToolBackend` expects `episode_id`, `result_json` and the `opsdesk-tool-error` trailer.
