# 0008. Idempotency keys for write tools: claim, run, record

- **Status:** accepted
- **Date:** 2026-12-23

## Context

A write can succeed while its reply is lost, so the caller retries. The retry must not apply
the write again, and should get the original result. MCP servers run as several stateless
replicas, so the record of past writes has to be shared.

## Decision

- **The agent runtime supplies the key** in `params._meta["opsdesk.dev/idempotency-key"]`:
  one key per intended write, reused only to retry it. The model never sees it. Write tools
  without a key are rejected; reads need none.
- **Each tool declares `write` in `tools.json`,** with no default. A test checks the flags
  against τ²'s tool types.
- **The kit claims `(episode_id, key)` in Postgres before calling the backend** (`INSERT ...
  ON CONFLICT DO NOTHING`), then records the outcome. A retry gets the recorded outcome,
  tool errors included. The same key with another tool or arguments is refused.
- **A claim without an outcome is never run again.** After a backend failure or a crash the
  write may or may not have happened, so the retry gets a protocol error.
- **The call and the recording are shielded from cancellation,** so a caller that gives up
  still finds the result on retry. The backend deadline bounds the wait.
- **`IdempotencyStore` protocol** with Postgres and in-memory adapters.

## Alternatives rejected

- **Key derived from tool and arguments.** Needs no cooperation from the caller, but blocks
  a legitimate second identical write (change an address, change it, change it back).
- **Release the claim when the backend fails.** A deadline or a dropped connection doesn't
  say whether the write ran; releasing risks a double refund.
- **Deduplicate inside the domain service,** atomically with the write. The only way to get
  an exact answer in every failure, but the service's state is in memory (ADR 0006), so
  there is no shared transaction to join. Revisit if the domain data moves to a database.

## Consequences

- At most once, not exactly once: in the rare unknown case the agent has to read the current
  state and, if the write is missing, retry with a new key. This includes failures where the
  write certainly did not run (backend unreachable).
- Both MCP servers now need `DATABASE_URL`; without Postgres they don't start, and readiness
  fails if it goes away (reads would still have worked).
- Rows are never deleted yet.
- Keys are scoped per episode, not per caller. Revisit with authentication.
