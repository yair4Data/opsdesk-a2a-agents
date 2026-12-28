# MCP servers (mcp_orders, mcp_billing) and mcp-server-kit

The agent-facing side of the domain: τ²'s retail tools over MCP, in front of the
[domain service](domain-service.md).

| Part | Role |
|---|---|
| [`mcp_server_kit/server.py`](../../packages/mcp-server-kit/src/mcp_server_kit/server.py) | Stateless Streamable HTTP app, argument validation, `/healthz`, `/readyz`, `ToolBackend` protocol. |
| [`idempotency.py`](../../packages/mcp-server-kit/src/mcp_server_kit/idempotency.py) | Writes run at most once per key; `IdempotencyStore` protocol. |
| [`adapters/jwt_verifier.py`](../../packages/mcp-server-kit/src/mcp_server_kit/adapters/jwt_verifier.py) | Checks bearer tokens against the issuer's published keys (JWKS). |
| [`deploy/keycloak/opsdesk-realm.json`](../../deploy/keycloak/opsdesk-realm.json) | Local authorization server: scopes, audiences, one client per agent. |
| [`adapters/postgres_idempotency.py`](../../packages/mcp-server-kit/src/mcp_server_kit/adapters/postgres_idempotency.py) | The shared store (table `tool_idempotency`). |
| [`audit.py`](../../packages/mcp-server-kit/src/mcp_server_kit/audit.py), [`adapters/log_audit.py`](../../packages/mcp-server-kit/src/mcp_server_kit/adapters/log_audit.py) | One event per tool call: `AuditHook` protocol, JSON log lines. |
| [`adapters/grpc_server.py`](../../packages/mcp-server-kit/src/mcp_server_kit/adapters/grpc_server.py) | `GrpcMcpServer`: wires all of these into one server. An app is this plus `tools.json`. |
| [`adapters/grpc_backend.py`](../../packages/mcp-server-kit/src/mcp_server_kit/adapters/grpc_backend.py) | Tool call to unary gRPC call, with a deadline. |
| [`apps/mcp_orders`](../../apps/mcp_orders) | Port 8001: account and order tools (11). |
| [`apps/mcp_billing`](../../apps/mcp_billing) | Port 8002: cancel, return, change payment (3). |

In Kubernetes: [platform](platform.md).

Design records: [ADR 0007](../adr/0007-mcp-servers.md), [ADR 0008](../adr/0008-idempotency-keys.md), [ADR 0009](../adr/0009-mcp-authorization.md).

## Authorization

```mermaid
sequenceDiagram
    participant A as agent
    participant K as Keycloak
    participant M as MCP server
    A->>K: client id + secret (client credentials)
    K-->>A: JWT (aud, scope, exp), signed
    M->>K: fetch public keys (cached)
    A->>M: POST /mcp with Authorization: Bearer JWT
    M->>M: signature, issuer, audience, expiry
    alt no token or a bad one
        M-->>A: 401 + where the resource metadata is
    else tool's scope missing
        M-->>A: JSON-RPC error "insufficient scope"
    else
        M-->>A: tool result
    end
```

| Client | Scopes | Accepted by |
|---|---|---|
| `agent-orchestrator` | all five | orders, billing |
| `agent-account` | `accounts:read`, `accounts:write`, `orders:read` | orders |
| `agent-order` | `orders:read`, `orders:write` | orders |
| `agent-billing` | `orders:read`, `billing:refund` | orders, billing |

Each tool's scope is the `scope` field in its app's `tools.json`. Protected Resource Metadata
is at `/.well-known/oauth-protected-resource/mcp` and needs no token; neither do the probes.

## How it works

```mermaid
sequenceDiagram
    participant A as agent
    participant M as MCP server (any replica)
    participant D as domain service
    A->>M: POST /mcp tools/call (name, arguments, _meta episode id)
    M->>M: known tool? episode id? arguments fit schema?
    M->>D: gRPC with deadline
    alt success
        D-->>M: result_json
        M-->>A: content, isError false
    else τ² tool error (opsdesk-tool-error trailer)
        D-->>M: status + message
        M-->>A: "Error: message", isError true
    else platform failure
        D-->>M: status
        M-->>A: JSON-RPC error
    end
```

### A write and its retry

```mermaid
sequenceDiagram
    participant A as agent
    participant M as MCP server
    participant P as Postgres
    participant D as domain service
    A->>M: tools/call (write) with idempotency key
    M->>P: claim (episode, key)
    M->>D: gRPC
    D-->>M: outcome
    M->>P: record outcome
    M--xA: reply lost
    A->>M: same call, same key (any replica)
    M->>P: claim: already taken, outcome recorded
    M-->>A: recorded outcome, domain service not called
```

## Key concepts

> [!IMPORTANT]
> **Idempotency.** One key per intended write; a retry reuses it and gets the first result.
> The key is claimed by an atomic insert, so two concurrent copies can't both run.

> [!IMPORTANT]
> **At most once.** If a claim has no recorded result (backend failed, server crashed), the
> write may or may not have happened. It is not run again: read the state, then decide.

> [!IMPORTANT]
> **Audience.** A server accepts only tokens whose `aud` is its own URL, so a token meant for
> one server can't be replayed against another.

> [!IMPORTANT]
> **Least privilege.** The authorization server decides what each agent may do; a prompt
> can't widen it. The account agent cannot obtain `billing:refund` at all.

> [!IMPORTANT]
> **Stateless.** No handshake, no session id. Each request carries its protocol version,
> capabilities and episode id in `_meta`, so any replica behind a round-robin Service can
> answer it.

> [!IMPORTANT]
> **Two kinds of failure.** "The tool said no" is a result (`isError: true`) the model can
> act on. "The platform broke" is a protocol error the runtime handles.

- **Audit events:** every call to a known tool leaves one, whatever happened: `ok`,
  `tool_error`, `rejected`, `denied` (no scope) or `failed` (platform broke, outcome of a write
  unknown). It names the client, tool, episode and idempotency key, and holds a hash of the
  arguments, not the arguments. Phase 4 adds an append-only table.
- **Rejected calls:** a result with `_meta["opsdesk.dev/rejected"]` was refused before the tool
  ran, so no state changed. The eval runner needs the difference
  ([ADR 0011](../adr/0011-platform-mode.md)).
- **Liveness vs readiness:** `/healthz` only says the process answers. `/readyz` also asks
  the domain service's gRPC health, and Postgres, and returns 503 if either is unavailable.
- **Configuration:** `MCP_ORDERS_` / `MCP_BILLING_` + `HOST`, `PORT`, `DOMAIN_TARGET`,
  `DEADLINE_SECONDS`. Defaults: `127.0.0.1`, 8001 / 8002, `localhost:50051`, 5. Both also need `DATABASE_URL`
  (unprefixed). Authentication needs `ISSUER`, `JWKS_URL` and `RESOURCE_URL` (same prefix;
  `RESOURCE_URL` defaults to `http://localhost:<port>/mcp`). A server won't start without them.

## Design decisions

See [ADR 0007](../adr/0007-mcp-servers.md): low-level SDK server, τ²'s definitions in
`tools.json`, episode id in `_meta`, the kit and its `ToolBackend` protocol.

## Pitfalls

> [!WARNING]
> **A new key means a new write.** A client that generates a key per attempt, not per
> intended write, gets no protection.

> [!WARNING]
> **Plain HTTP and a dev-mode Keycloak.** Fine on localhost; a bearer token on an open
> network needs TLS. `start-dev` also forgets everything when the container is removed.

> [!WARNING]
> **`tools/list` is not filtered by scope.** A token sees every tool's name, but calling one
> without its scope is refused.

> [!WARNING]
> **The issuer is compared as an exact string.** Inside a cluster the URL an agent used to
> get the token must be the one the server expects.

> [!WARNING]
> **A `grpc.aio` channel belongs to one event loop.** Create it inside the loop that serves
> (`create_app` runs inside `asyncio.run`).

> [!WARNING]
> **A hash is not anonymization.** Arguments such as an order id are easy to guess and hash
> again. Treat the audit log as personal data.

> [!WARNING]
> **Binding to `127.0.0.1` turns on the SDK's DNS-rebinding check:** requests with another
> `Host` header are refused. In a container set `..._HOST=0.0.0.0`.

## How to observe and test it

```sh
uv run pytest packages/mcp-server-kit apps/mcp_orders   # kit with a fake; 14-tool parity end to end
make db-up && make test-db                               # the Postgres store, concurrent claims
make auth-up                                             # Keycloak on :8080
kubectl --context kind-opsdesk logs deploy/mcp-billing | grep audit   # audit events in the cluster
set -a; . ./.env; set +a                                 # DATABASE_URL, MCP_*_ISSUER, MCP_*_JWKS_URL
TAU2_DATA_DIR=... uv run domain-service &
uv run mcp-orders &
curl localhost:8001/readyz
TOKEN=$(curl -s http://localhost:8080/realms/opsdesk/protocol/openid-connect/token \
  -d grant_type=client_credentials -d client_id=agent-orchestrator \
  -d client_secret="$AGENT_ORCHESTRATOR_CLIENT_SECRET" | python3 -c 'import json,sys;print(json.load(sys.stdin)["access_token"])')
# Start an episode first (grpcurl, see domain-service.md), then:
curl -s localhost:8001/mcp \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Accept: application/json, text/event-stream' -H 'Content-Type: application/json' \
  -H 'MCP-Protocol-Version: 2026-07-28' -H 'Mcp-Method: tools/call' -H 'Mcp-Name: list_all_product_types' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"list_all_product_types","arguments":{},
       "_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28",
                "io.modelcontextprotocol/clientCapabilities":{},
                "opsdesk.dev/episode-id":"e1"}}}'
```

For a write tool, add `"opsdesk.dev/idempotency-key":"k1"` to `_meta`. Stored claims:
`SELECT * FROM tool_idempotency WHERE outcome IS NULL;` lists writes with unknown outcomes.
