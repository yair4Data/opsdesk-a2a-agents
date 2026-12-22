# MCP servers (mcp_orders, mcp_billing) and mcp-server-kit

The agent-facing side of the domain: τ²'s retail tools over MCP, in front of the
[domain service](domain-service.md).

| Part | Role |
|---|---|
| [`mcp_server_kit/server.py`](../../packages/mcp-server-kit/src/mcp_server_kit/server.py) | Stateless Streamable HTTP app, argument validation, `/healthz`, `/readyz`, `ToolBackend` protocol. |
| [`adapters/grpc_backend.py`](../../packages/mcp-server-kit/src/mcp_server_kit/adapters/grpc_backend.py) | Tool call to unary gRPC call, with a deadline. |
| [`apps/mcp_orders`](../../apps/mcp_orders) | Port 8001: account and order tools (11). |
| [`apps/mcp_billing`](../../apps/mcp_billing) | Port 8002: cancel, return, change payment (3). |

Design record: [ADR 0007](../adr/0007-mcp-servers.md).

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

## Key concepts

> [!IMPORTANT]
> **Stateless.** No handshake, no session id. Each request carries its protocol version,
> capabilities and episode id in `_meta`, so any replica behind a round-robin Service can
> answer it.

> [!IMPORTANT]
> **Two kinds of failure.** "The tool said no" is a result (`isError: true`) the model can
> act on. "The platform broke" is a protocol error the runtime handles.

- **Liveness vs readiness:** `/healthz` only says the process answers. `/readyz` also asks
  the domain service's gRPC health, and returns 503 if it isn't serving.
- **Configuration:** `MCP_ORDERS_` / `MCP_BILLING_` + `HOST`, `PORT`, `DOMAIN_TARGET`,
  `DEADLINE_SECONDS`. Defaults: `127.0.0.1`, 8001 / 8002, `localhost:50051`, 5.

## Design decisions

See [ADR 0007](../adr/0007-mcp-servers.md): low-level SDK server, τ²'s definitions in
`tools.json`, episode id in `_meta`, the kit and its `ToolBackend` protocol.

## Pitfalls

> [!WARNING]
> **No authentication yet.** Keep the servers on localhost or inside the cluster.

> [!WARNING]
> **A `grpc.aio` channel belongs to one event loop.** Create it inside the loop that serves
> (`create_app` runs inside `asyncio.run`).

> [!WARNING]
> **Binding to `127.0.0.1` turns on the SDK's DNS-rebinding check:** requests with another
> `Host` header are refused. In a container set `..._HOST=0.0.0.0`.

## How to observe and test it

```sh
uv run pytest packages/mcp-server-kit apps/mcp_orders   # kit with a fake; 14-tool parity end to end
TAU2_DATA_DIR=... uv run domain-service &
uv run mcp-orders &
curl localhost:8001/readyz
# Start an episode first (grpcurl, see domain-service.md), then:
curl -s localhost:8001/mcp \
  -H 'Accept: application/json, text/event-stream' -H 'Content-Type: application/json' \
  -H 'MCP-Protocol-Version: 2026-07-28' -H 'Mcp-Method: tools/call' -H 'Mcp-Name: list_all_product_types' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"list_all_product_types","arguments":{},
       "_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28",
                "io.modelcontextprotocol/clientCapabilities":{},
                "opsdesk.dev/episode-id":"e1"}}}'
```
