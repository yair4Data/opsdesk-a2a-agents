# opsdesk-proto (package) and `proto/opsdesk/v1/domain.proto`

The gRPC contract between the domain service (server) and its clients (the MCP servers,
phase 2), and the Python code buf generates from it.

| File | Role |
|---|---|
| [`proto/opsdesk/v1/domain.proto`](../../proto/opsdesk/v1/domain.proto) | The contract: 4 services, 16 RPCs. Edited by hand. |
| [`buf.yaml`](../../buf.yaml) | buf workspace: module `proto/`, `STANDARD` lint, `FILE` breaking rules. |
| [`buf.gen.yaml`](../../buf.gen.yaml) | Code generation: Python messages, `.pyi` type stubs, gRPC stubs. |
| [`packages/opsdesk-proto/src/opsdesk/v1/`](../../packages/opsdesk-proto/src/opsdesk/v1/) | Generated code, committed. Never edited by hand. |
| [`test_proto_matches_tau2.py`](../../apps/domain_service/tests/test_proto_matches_tau2.py) | Drift test: one RPC per τ² retail tool, same arguments. |

Design record: [ADR 0005](../adr/0005-domain-proto.md).

## How it works

```mermaid
flowchart LR
    P[domain.proto] -- buf lint --> P
    P -- buf generate --> G["opsdesk.v1<br/>domain_pb2 (messages)<br/>domain_pb2.pyi (types)<br/>domain_pb2_grpc (stubs)"]
    G --> S["domain_service<br/>implements *Servicer"]
    G --> C["MCP servers<br/>call *Stub"]
    S -- wraps --> T[τ² RetailTools]
```

1. You edit `domain.proto`, then run `make proto` (`buf lint` + `buf generate`).
2. buf sends the proto to its registry's hosted plugins and writes three Python files.
3. The server subclasses `OrderServiceServicer` (and the others) and is registered with
   `add_OrderServiceServicer_to_server`; clients build an `OrderServiceStub(channel)`.
4. Every call names an `episode_id`; the response's `result_json` is τ²'s tool output,
   byte for byte.

| Service | RPCs |
|---|---|
| `EpisodeService` | `StartEpisode`, `EndEpisode` |
| `AccountService` | `FindUserIdByEmail`, `FindUserIdByNameZip`, `GetUserDetails`, `ModifyUserAddress` |
| `OrderService` | `GetOrderDetails`, `GetProductDetails`, `GetItemDetails`, `ListAllProductTypes`, `ModifyPendingOrderAddress`, `ModifyPendingOrderItems`, `ExchangeDeliveredOrderItems` |
| `BillingService` | `CancelPendingOrder`, `ReturnDeliveredOrderItems`, `ModifyPendingOrderPayment` |

## Key concepts

> [!IMPORTANT]
> **The field number is the wire identity, not the name.** On the wire a field is sent as
> `(number, type)`; the name exists only in your code. Renaming a field breaks source code
> but not old clients. Changing a number (or a type) silently breaks them: old clients read
> the bytes as a different field. To remove a field, delete it and `reserved` its number.
> `buf breaking` in CI enforces this.

> [!IMPORTANT]
> **proto3 has no "missing" for scalars.** An unset `string` reads as `""`, an unset
> number as `0`. The server can't tell "not sent" from "sent empty", so it must validate
> required fields itself (e.g. an empty `episode_id`).

- **Unary RPC:** one request, one response. All 16 RPCs are unary; streaming isn't needed
  for tool calls.
- **Stub vs servicer:** the generated client class (`*Stub`) and the base class the server
  implements (`*Servicer`).

## Design decisions

See [ADR 0005](../adr/0005-domain-proto.md): typed requests but verbatim `result_json`
responses (strict replay), `episode_id` as field 1 everywhere, services split by future
scope, generated code committed in its own package.

## Pitfalls

> [!WARNING]
> **Generator and runtime versions must agree.** `domain_pb2.py` checks at import that the
> installed `protobuf` runtime is at least as new as the generator. When you bump a plugin
> in `buf.gen.yaml`, bump `protobuf` / `grpcio` in `packages/opsdesk-proto/pyproject.toml`.

> [!WARNING]
> **Don't edit generated files.** `make proto` overwrites them, and CI's "generated code is
> up to date" step fails if they differ from what buf produces.

## How to observe and test it

- `make proto`: lint and regenerate. `buf breaking --against '.git#branch=main'`: check a
  change locally before CI does.
- `uv run pytest apps/domain_service`: the drift test.
- Once the service runs (next item), `grpcurl -plaintext localhost:<port> list` shows the
  services through server reflection.
