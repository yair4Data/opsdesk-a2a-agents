# domain_service (app)

The gRPC server behind `domain.proto`: τ²-bench's retail database and tools, one isolated
copy per episode. The MCP servers call it; nothing else changes τ² state in platform mode.

| Module | Role |
|---|---|
| [`episodes.py`](../../apps/domain_service/src/domain_service/episodes.py) | `EpisodeStore`: one τ² `Environment` per episode; `call` runs a tool through τ²'s `get_response`. |
| [`server.py`](../../apps/domain_service/src/domain_service/server.py) | Servicers built from the proto, deadline and argument checks, `status_for`, health, reflection, `main` (the `domain-service` command). |
| [`tests/test_server.py`](../../apps/domain_service/tests/test_server.py) | Real gRPC channel, in-process server: parity with τ², isolation, error codes, health. |
| [`tests/fixtures/retail_db_small.json`](../../apps/domain_service/tests/fixtures/retail_db_small.json) | One user, a pending and a delivered order, three products, cut from τ²'s retail DB, so tests need no τ² data dir. |

Design records: [ADR 0005](../adr/0005-domain-proto.md) (the contract),
[ADR 0006](../adr/0006-domain-service.md) (this service).

## How it works

```mermaid
sequenceDiagram
    participant C as client (MCP server)
    participant S as domain service
    participant E as EpisodeStore
    participant T as τ² Environment (episode copy)
    C->>S: StartEpisode(episode_id), deadline 2 s
    S->>E: start: deep-copy base RetailDB
    C->>S: CancelPendingOrder(episode_id, order_id, reason), deadline 2 s
    S->>S: deadline present and not passed? episode_id set?
    S->>E: call(episode_id, "cancel_pending_order", {order_id, reason})
    E->>T: get_response(ToolCall)
    T-->>E: ToolMessage(content, error)
    alt τ² tool succeeded
        S-->>C: OK, result_json = content
    else τ² tool error
        S-->>C: NOT_FOUND / INVALID_ARGUMENT / FAILED_PRECONDITION,<br/>message = τ² text, trailer opsdesk-tool-error: true
    end
    C->>S: EndEpisode(episode_id)
```

## Key concepts

> [!IMPORTANT]
> **Same code path as the benchmark.** The service doesn't reimplement or reserialize
> anything: it calls `Environment.get_response`, the method τ² itself uses in benchmark
> mode. That's what makes platform-mode replay scores match. The parity test is the proof.

> [!IMPORTANT]
> **The server enforces deadlines, it doesn't just honour them.** A client deadline travels
> as the `grpc-timeout` header. The server refuses calls without one, and refuses to start
> a call whose deadline already passed: for a write, starting work the client gave up on
> is how double refunds begin.

- **Status code mapping** (`status_for`): "not found" → `NOT_FOUND`; bad arguments →
  `INVALID_ARGUMENT`; wrong state → `FAILED_PRECONDITION`. None of them is worth retrying.
- **Trailing metadata** carries `opsdesk-tool-error: true` on τ² tool errors, so a client
  can tell "the tool said no" (show it to the agent) from "the platform failed" (raise).
- **Graceful shutdown:** SIGTERM sets health to `NOT_SERVING`, then `server.stop(grace)`
  lets running calls finish.

## Design decisions

See [ADR 0006](../adr/0006-domain-service.md): τ²'s own `get_response`, in-memory episodes
(so one replica), error trailer instead of OK-with-error, required deadlines,
descriptor-generated handlers.

## Pitfalls

> [!WARNING]
> **This service is stateful.** Running two replicas behind a round-robin Service would send
> an episode's calls to a pod that never saw `StartEpisode`. Keep `replicas: 1` until
> calls are routed by `episode_id`.

> [!WARNING]
> **grpcio's `time_remaining()` doesn't return `None` without a deadline.** It returns
> ~9.2e18 seconds. A check for `None` alone lets deadline-less calls through, which is
> exactly what the first version of this server did until its test caught it.

> [!WARNING]
> **protobuf 7 removed `FieldDescriptor.label`.** Use `field.is_repeated`. Older examples
> online still show `field.label == LABEL_REPEATED`.

## How to observe and test it

```sh
uv run pytest apps/domain_service      # parity, isolation, errors, health
TAU2_DATA_DIR=... uv run domain-service # listens on :50051 (DOMAIN_SERVICE_PORT)
grpcurl -plaintext localhost:50051 list
grpcurl -plaintext -max-time 2 -d '{"episode_id":"e1"}' localhost:50051 opsdesk.v1.EpisodeService/StartEpisode
grpcurl -plaintext -max-time 2 -d '{"episode_id":"e1","order_id":"#W8770097"}' \
  localhost:50051 opsdesk.v1.OrderService/GetOrderDetails
grpcurl -plaintext -max-time 2 -v -d '{"episode_id":"e1","order_id":"#nope"}' \
  localhost:50051 opsdesk.v1.OrderService/GetOrderDetails   # NotFound + opsdesk-tool-error trailer
grpcurl -plaintext -d '{"episode_id":"e1"}' localhost:50051 opsdesk.v1.EpisodeService/StartEpisode
                                         # no -max-time: InvalidArgument "every call needs a deadline"
```
