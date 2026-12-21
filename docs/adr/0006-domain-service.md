# 0006. Domain gRPC service: τ²'s own code path, mapped errors, required deadlines

- **Status:** accepted
- **Date:** 2026-12-20

## Context

The domain service implements `domain.proto` ([ADR 0005](0005-domain-proto.md)) on top of
τ²'s retail tools. Platform-mode scores must match benchmark mode, which means every tool
output has to equal what τ²'s own environment would record. τ² signals every tool failure
with a bare `ValueError`, and its environment turns it into the string `"Error: <message>"`.

## Decision

- **Call τ² through `Environment.get_response`,** the same method benchmark mode uses, not
  through `RetailTools` directly. That reproduces τ²'s serialization and error text exactly.
  A parity test runs all 14 RPCs (successes and errors) against a reference τ²
  environment and requires identical strings.
- **One environment per episode, in memory.** The base database is loaded once at startup;
  `StartEpisode` deep-copies it (`get_environment(db=base, policy="")`), `EndEpisode` drops
  it. No retail task has an initial state, so a fresh copy is all an episode needs.
- **Tool errors become gRPC status codes,** picked from τ²'s message: "not found" →
  `NOT_FOUND`; invalid or mismatched arguments → `INVALID_ARGUMENT`; anything else (order
  not pending, insufficient balance, ambiguous lookup) → `FAILED_PRECONDITION`. The status
  message is τ²'s text, and the trailing metadata `opsdesk-tool-error: true` marks it as a
  tool result. The MCP layer rebuilds `"Error: <message>"` from those and hands it to the
  agent; failures without the flag are infrastructure errors it must not show as tool
  output.
- **Every call must carry a deadline.** A call without one is rejected with
  `INVALID_ARGUMENT`; a call whose deadline has already passed is rejected with
  `DEADLINE_EXCEEDED` before any work, so a write the client gave up on never starts.
- **Handlers are generated from the proto descriptors** in one loop: RPC `CancelPendingOrder`
  calls τ² tool `cancel_pending_order` with the request's fields as arguments. The drift
  test (ADR 0005) guarantees the names and arguments line up.
- **Standard health and reflection services.** `grpc.health.v1.Health` reports `SERVING`
  for the server and each service; on SIGTERM it switches to `NOT_SERVING`, then the server
  gives in-flight calls `grace_seconds` to finish. Reflection lets `grpcurl` work without
  the `.proto`.
- **Configuration** is `DomainServiceSettings` (`DOMAIN_SERVICE_PORT`, `_MAX_WORKERS`,
  `_GRACE_SECONDS`); τ² finds its data through `TAU2_DATA_DIR`.

## Alternatives rejected

- **Call `RetailTools` methods directly and serialize ourselves.** Fewer τ² internals in the
  path, but a second copy of τ²'s `to_json_str` and error formatting that can drift.
- **Return tool errors as OK responses** with an error field. Simpler for the MCP layer, but
  hides failures from gRPC-aware tooling (metrics by status code, retries, `grpcurl`), and
  the plan asks for mapped status codes. A distinct `opsdesk-tool-error` flag keeps both.
- **`google.rpc.Status` rich error details** instead of a metadata flag. The standard way to
  attach structured error data, but it needs the `grpcio-status` dependency and a details
  message for one boolean.
- **Default a missing deadline on the server** (e.g. 10 s). Hides the client bug the
  deadline rule exists to catch.
- **Episodes in Postgres or Redis.** Needed only for more than one replica; τ²'s database
  is an in-memory Pydantic model, so every call would load and save the whole thing.

## Consequences

- **The domain service is stateful: it runs as exactly one replica** (no HPA). Episodes
  live in that pod's memory; a restart loses running episodes, which the eval runner
  records as errors. Several replicas would need routing by `episode_id`. The MCP servers
  in front of it stay stateless.
- An episode whose client crashes before `EndEpisode` stays in memory until restart
  (a few MB each). The eval runner must end episodes in a `finally`.
- grpcio reports a missing deadline as a remaining time of ~9.2e18 s, not the `None` its
  docs describe; the server treats anything over a day as "no deadline".
- The status mapping reads τ²'s English messages. A τ² upgrade that rewords them could
  shift a code (never the message the agent sees); the `status_for` test pins today's
  wording.
