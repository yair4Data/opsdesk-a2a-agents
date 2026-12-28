# gRPC and Protobuf

## In one sentence

gRPC calls a typed function on another machine: the contract is a `.proto` file whose fields
are identified by number, and every call has a deadline and ends in a status code.

## How it works

**The contract.** `domain.proto` defines messages and services; `buf` generates a *stub* (client
class) and a *servicer* (server base class). On the wire a field is (number, type, value). The
name never travels.

| Change | Old clients |
|---|---|
| Rename a field | Fine: same number |
| Add a field | Fine: unknown numbers are skipped |
| Change a number or a type | Broken, often silently |
| Delete a field | Fine if the number is `reserved` |

**One call in this project.**

```
MCP server --(CancelPendingOrder, grpc-timeout: 5 s)--> domain service
             deadline present? already passed? episode known?
             run τ²'s tool on this episode's database
           <-- OK + result_json
           <-- or a status + message + trailer "opsdesk-tool-error: true"
```

**Two kinds of failure share the status channel.** "Order not pending" is the tool saying no;
"unknown episode" is the platform failing. Both are non-OK, so a trailer marks the first kind.
The MCP server shows that one to the model and raises the other.

**Retries.** `UNAVAILABLE` is worth retrying with backoff. `DEADLINE_EXCEEDED` only if the call
is safe to repeat. `INVALID_ARGUMENT`, `NOT_FOUND` and `FAILED_PRECONDITION` never: the same
request gets the same answer.

## What surprised me / what I got wrong at first

- **The default deadline is infinite.** The server therefore refuses calls without one.
- **`time_remaining()` doesn't return `None` without a deadline**, whatever the docs say: it
  returns about 9.2e18 seconds. The first version of the check let those calls through.
- **A client's timeout says nothing about the server.** The write may be done, half done or
  never started.
- **proto3 has no "missing" for plain fields.** Unset and empty string look the same.
- **Generic handlers paid off.** RPC names map to tool names, so 14 handlers are one loop over
  the proto descriptors, and a test guards the mapping.

## Trade-offs and alternatives

- **gRPC vs REST vs MCP.** gRPC between our own services: typed, fast, deadlines built in. REST
  at the edge: any client can call it. MCP between agent and tools: a model can discover and
  call tools in a standard way.
- **`result_json` as a string vs typed responses.** τ² compares tool output exactly, so the
  string is passed through untouched. The cost: responses are opaque to other clients.
- **One replica.** Episodes live in memory. Scaling out needs routing by episode or a database.

## How it shows up in this repo

- [`domain.proto`](../../proto/opsdesk/v1/domain.proto) and its CI check, `buf breaking`.
- [`domain_service/server.py`](../../apps/domain_service/src/domain_service/server.py): deadline
  checks, status mapping, health.
- [`grpc_backend.py`](../../packages/mcp-server-kit/src/mcp_server_kit/adapters/grpc_backend.py):
  the client side.
- [`resilience`](../components/resilience.md): retries inside one deadline budget.
- [ADR 0005](../adr/0005-domain-proto.md), [ADR 0006](../adr/0006-domain-service.md),
  [primer §1](primers/02-phase-2.md).

## Interview questions I can now answer

- **What happens to old clients if you rename a field? Change its number?** A rename is
  invisible on the wire; only source code using the old name changes. A new number breaks old
  clients silently: they write to a number the server ignores or reads as something else.
- **Deadline or timeout?** A deadline is a point in time that travels with the call, so the
  server can see what is left and refuse work nobody is waiting for. A timeout is known only to
  whoever set it.
- **When would you use gRPC vs REST vs MCP?** Inside, at the edge, and between agent and tools,
  for the reasons above.
- **Which status codes do you retry?** `UNAVAILABLE` with backoff and jitter;
  `DEADLINE_EXCEEDED` if idempotent; the rest not.
