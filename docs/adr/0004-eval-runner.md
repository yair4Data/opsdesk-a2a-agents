# 0004. Eval runner: agent-evals block from the start, errors apart from failures, a fail-closed cost cap

- **Status:** accepted
- **Date:** 2026-12-17

## Context

Phase 1 needs a runner that plays N τ² tasks × k trials with a concurrency limit, stores
every trajectory in Postgres, and enforces a per-run cost cap (plan section 10). ADR 0002
added requirements: drive τ² from Python, keep the NL-assertion judge local, put timeouts on
every model call and episode, and record aborted episodes as errors, apart from pass^k.

The plan's order was: write the runner first, then extract an `agent-evals` block "once you
have two stores". Building the runner showed that the second implementations exist from
day one. Unit tests can't use Docker, so they need an in-memory store next to Postgres,
and they need a fake benchmark next to τ².

## Decision

1. **Build it as the `agent-evals` block straight away.** The ports `TaskSource` and
   `TrajectoryStore` and the data models go in `opsdesk_contracts.evals`. The framework-free
   runner goes in `agent_evals.core`, and τ², Postgres and in-memory code in
   `agent_evals.adapters`. An import-linter contract forbids `agent_evals.core` from
   importing `tau2`, `langgraph`, `psycopg`, `litellm` or the adapters. The domain wiring (a
   CLI that registers our agent and reads `.env`) lives in the orchestrator app, because a
   package never imports an app.
2. **Three episode outcomes.** `success` (reward 1), `failure` (scored, not solved) and
   `error` (no verdict). An episode is an error when the source raises (a model-call
   timeout, our agent's `EmptyReplyError`), when τ² ends it with `timeout`, `user_error`,
   `infrastructure_error` or `unexpected_error`, or when τ² returns no reward. Other τ²
   endings are scored, including `agent_error` (the agent broke τ²'s message protocol),
   `max_steps` and `too_many_errors`: those are the agent's fault. In Postgres, `success` is
   a generated column: true, false, or NULL for errors.
3. **Concurrency:** an `asyncio.Semaphore` limits episodes in flight (default 1: one Ollama
   instance serves one request at a time well). Each episode runs in a worker thread
   (`asyncio.to_thread`), because τ² is blocking code. Jobs run trial-major (every task once
   before any repeats), so a run cut short still covers each task.
4. **Cost cap, fail-closed:** each job checks the budget after it gets a slot, and starts
   only while spend ≤ cap. Spend is the sum of finished episodes' agent and user costs.
   If a scored episode's cost is unknown (a hosted model LiteLLM has no price for), the run
   stops: a cap that can't be checked protects nothing. A crashed episode's lost partial
   cost counts as 0, so one timeout can't end a free local run. The run is then marked
   `stopped_on_budget`. Episodes already running finish and are stored.
5. **Seeds:** trial seeds come from the base seed as τ²'s batch runner derives them, so
   `--seed 300` here and `tau2 run --seed 300` play the same seeds.
6. **Schema v1** is the plan's section 9, plus: `judge_model`, `model_digests` (ADR 0001),
   `settings`, `cost_cap_usd`, `status` and `cost_usd` on `eval_run`; `seed`, `status`,
   `reward`, `termination_reason`, `error`, tokens and `reply_retries` on `episode`; a foreign
   key from `tool_call` to `turn`. It's applied with `CREATE ... IF NOT EXISTS` on every
   start. There's no migration tool until the first change to an existing table.
7. **Local Postgres in Docker Compose** (`make db-up`), until phase 2 puts it in kind.

## Alternatives rejected

- **Runner first in an app, extracted later.** The plan's order. It would move the same
  code a week later, with the second store and fake already written.
- **Counting crashes as failures.** It mixes infrastructure trouble (a hung Ollama call)
  into the agent's reliability number. pass^k is only meaningful over episodes that got
  a verdict.
- **Treating unknown cost as $0.** That's the silent failure a cost cap exists to prevent.
- **Process pool instead of threads.** τ²'s registry and our agent registration are
  per-process, and a local model is the bottleneck, not the Python GIL.
- **Alembic now.** One schema version doesn't need a migration framework. The first change
  to an existing table brings one (or numbered SQL files).

## Consequences

- The plan's "Extract `agent-evals`" item is done together with the runner.
- Ctrl-C or a store failure marks the run `failed` before re-raising. Episodes stored until
  then stay valid.
- A worker thread can't be killed: a hung model call ends only at its per-call timeout
  (300 s), and an episode only at τ²'s wall-clock check between steps (1800 s).
- τ² prices user-simulator calls itself and logs 0.0 when it can't. With a hosted user
  model that LiteLLM can't price, the cap undercounts. Not a concern while every role is
  local (ADR 0001).
