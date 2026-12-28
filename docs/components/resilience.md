# resilience (package)

Deadline budgets and retries with backoff. Standard library only, no project imports.
A circuit breaker and the client wrappers come in phase 4.

| Module | Role |
|---|---|
| [`deadline.py`](../../packages/resilience/src/resilience/deadline.py) | `Deadline`: one time budget for an operation, on the monotonic clock. |
| [`retry.py`](../../packages/resilience/src/resilience/retry.py) | `RetryPolicy` and `retry`. |

Used by [`platform_tools.py`](../../apps/orchestrator/src/orchestrator/platform_tools.py) for
the gRPC episode calls and the MCP tool calls. Design record:
[ADR 0011](../adr/0011-platform-mode.md).

## How it works

```mermaid
flowchart TD
    C["call(timeout = min(attempt timeout, time left))"] -->|returns| R[result]
    C -->|raises| Q{"retry_on(error),<br/>attempts left, and time<br/>left after the wait?"}
    Q -->|no| E[raise that error]
    Q -->|yes| W["wait random(0, min(max, base · 2^n))"] --> C
```

## Key concepts

> [!IMPORTANT]
> **Retry only what is safe to run twice.** A lost reply doesn't say whether the work was
> done. Reads are safe. Writes are safe only with an idempotency key, reused by every retry.

> [!IMPORTANT]
> **Backoff and jitter.** Waiting longer after each failure gives the server room to recover.
> Randomizing the wait keeps clients that failed together from returning together (a
> *thundering herd*). *Full jitter* picks anywhere between 0 and the backoff ceiling.

> [!IMPORTANT]
> **A deadline budget covers the whole operation.** With only a per-attempt timeout, 3
> attempts of 10 s plus waits can take over 30 s when the caller wanted an answer in 15.

## Pitfalls

> [!WARNING]
> **Retry amplification.** If every layer retries 3 times, three layers make 27 calls. Retry
> at one layer: here, the agent runtime.

> [!WARNING]
> **`call` must enforce the timeout it is given.** `retry` doesn't cancel anything; the client
> library does, because it can also tell the server.

> [!WARNING]
> **An answered error is not a lost reply.** The runtime retries only `UNAVAILABLE`, closed
> connections and timeouts, never an error the server chose to send.

## How to test it

`uv run pytest packages/resilience`. The tests pass their own `sleep`, so they don't wait.
