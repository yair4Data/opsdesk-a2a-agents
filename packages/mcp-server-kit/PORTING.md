# Porting mcp-server-kit

- **Implement:** `ToolBackend` (or use `GrpcToolBackend` if your RPCs follow its convention),
  and a `ready` check.
- **Provide:** a `tools.json` list of `name`, `write`, `scope`, `description`, `input_schema`.
- **For write tools:** an `IdempotencyStore`; `PostgresIdempotencyStore` creates its own table
  (`create_schema()` before serving).
- **For authentication:** a `TokenVerifier` (`JwtVerifier` for any OAuth server issuing RS256
  JWTs), with your server's URL as the token audience and `scope` as a space-separated claim.
- **For an audit trail:** an `AuditHook` (`LogAuditHook` writes JSON log lines).
- **Shortcut:** if your backend is gRPC with a health service, `GrpcMcpServer`
  (`adapters/grpc_server.py`) wires all of the above; you add `tools.json` and settings.
- **Settings:** `McpServerSettings` (`host`, `port`, `issuer`, `jwks_url`, `resource_url`); subclass it for your env prefix.
- **Known coupling:** the `_meta` key `opsdesk.dev/episode-id` is required on every call, `opsdesk.dev/idempotency-key` on writes;
  refused calls are marked `opsdesk.dev/rejected`;
  `GrpcToolBackend` expects `episode_id`, `result_json` and the `opsdesk-tool-error` trailer.
