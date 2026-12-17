# agent-evals (package)

Plays an agent over a benchmark, **N tasks × k trials**, and stores every episode. Scoring
across episodes (pass^k, cost per success) comes next, in "Scorers v1".

| Module | Role |
|---|---|
| [`core/runner.py`](../../packages/agent-evals/src/agent_evals/core/runner.py) | `run_eval`: jobs, semaphore, budget, error episodes. No vendor imports. |
| [`adapters/tau2_source.py`](../../packages/agent-evals/src/agent_evals/adapters/tau2_source.py) | τ² as a `TaskSource`: judge override, one episode, `to_episode`. |
| [`adapters/postgres_store.py`](../../packages/agent-evals/src/agent_evals/adapters/postgres_store.py) + [`postgres_schema.sql`](../../packages/agent-evals/src/agent_evals/adapters/postgres_schema.sql) | Schema v1 and the store. |
| [`adapters/memory_store.py`](../../packages/agent-evals/src/agent_evals/adapters/memory_store.py) | The test fake. |
| [`opsdesk_contracts/evals.py`](../../packages/opsdesk-contracts/src/opsdesk_contracts/evals.py) | The ports and models the core depends on. |
| [`orchestrator/run_eval.py`](../../apps/orchestrator/src/orchestrator/run_eval.py) | Wiring: `.env`, git SHA, Ollama digests, agent registration, CLI. |

Design record: [ADR 0004](../adr/0004-eval-runner.md). Integration with τ²:
[ADR 0002](../adr/0002-tau2-integration.md).

## How it works

```mermaid
sequenceDiagram
    participant CLI as opsdesk-eval (app)
    participant R as run_eval (core)
    participant S as Tau2TaskSource
    participant T as τ² (orchestrator + evaluator)
    participant DB as PostgresStore
    CLI->>S: Tau2TaskSource(settings): judge override, run config
    CLI->>R: run_eval(source, store, run, settings)
    R->>DB: create_run (models, digests, settings, cap)
    par up to `concurrency` jobs
        R->>R: acquire semaphore, check budget
        R->>S: run_episode (worker thread)
        S->>T: build_text_orchestrator + run_simulation
        T-->>S: SimulationRun (messages, reward, termination)
        S-->>R: Episode (success / failure / error)
        R->>DB: save_episode (episode + turns + tool calls, one transaction)
        R->>R: add cost to spend
    end
    R->>DB: finish_run (completed / stopped_on_budget / failed)
```

Run it: `make db-up`, have Ollama running, then `make eval TASKS=0,1 TRIALS=1`. Settings
come from `.env` (`DATABASE_URL`, `TAU2_DATA_DIR`, `OLLAMA_URL`; see `.env.example`).

## Key concepts

> [!IMPORTANT]
> **Ports and adapters, for real.** `run_eval` asks for "something with `run_episode`" and
> "something with `save_episode`" (`typing.Protocol`, so no inheritance needed). τ² and
> Postgres are two adapters; the unit tests plug in a fake benchmark and an in-memory store,
> and run in milliseconds with no Docker, data or model. import-linter enforces it: the
> core can't import `tau2`, `psycopg`, `langgraph` or `litellm`.

> [!IMPORTANT]
> **Error ≠ failure.** A *failure* is a verdict on the agent: the episode ran and the task
> wasn't solved. An *error* means there was no verdict: a timeout, a crash, a broken user
> simulator. pass^k is computed only over episodes with a verdict; errors are reported next
> to it. Otherwise a flaky Ollama looks like an unreliable agent.

> [!IMPORTANT]
> **asyncio + threads.** The event loop schedules jobs and owns the shared state (spend,
> store writes), so that state needs no locks. Each τ² episode is blocking code, so it runs
> in a worker thread via `asyncio.to_thread`. The semaphore caps how many run at once. The
> budget is checked *after* a job gets its slot, so it sees every episode that finished
> while it waited.

- **Fail-closed cost cap:** an unknown cost stops the run, unless it's a crashed episode's
  lost cost (counted as 0). See ADR 0004.
- **Trial-major order:** all tasks once, then all again, so a run stopped by the budget
  still covers every task.
- **Seeds:** `trial_seeds(base, k)` matches τ²'s batch runner, so runs line up with
  `tau2 run --seed`.
- **One transaction per episode:** the episode row, its turns and its tool calls are
  written together or not at all.
- **What a run records** (`eval_run`): git SHA (with `-dirty` for uncommitted changes),
  each role's model, the Ollama digests, sampling args, timeouts, k and task ids, the cap,
  final status and cost. Two runs are comparable only if all of these match except the one
  variable under test.

## Pitfalls

> [!WARNING]
> **The judge override must target `tau2.evaluator.evaluator_nl_assertions`, not
> `tau2.config`.** The evaluator module copies the constant at import, so changing
> `tau2.config` afterwards changes nothing, and the paid default judge keeps running. A unit
> test calls the real evaluator with a fake `generate` and checks which model it got.

> [!WARNING]
> **`TAU2_DATA_DIR` must be set before τ² is first imported.** τ² reads it once, at import.
> The CLI sets it from `.env`, then imports the τ² adapter.

> [!WARNING]
> **τ²'s own `agent_cost` is useless for text runs** (always `None`, because of the
> canned greeting). `to_episode` recomputes cost, skipping messages that have no usage.

> [!WARNING]
> **Threads can't be killed.** A hung model call holds its worker until the per-call
> timeout (300 s). Never run without `timeout` in the model args.

> [!WARNING]
> **Editing `postgres_schema.sql` doesn't change an existing database.**
> `CREATE TABLE IF NOT EXISTS` skips tables that exist. Until there's a migration tool,
> change an existing table with a migration, or `make db-down` and delete the `pgdata`
> volume in development.

## How to observe and test it

- `make test`: runner, τ²-adapter and memory-store tests, no Docker or data needed.
- `make db-up && make test-db`: the Postgres store round trip against the real database.
- Watch a run: `docker compose exec postgres psql -U opsdesk -c "SELECT run_id, status,
  cost_usd FROM eval_run ORDER BY started_at DESC LIMIT 5"`; then episodes by
  `run_id` (`status`, `reward`, `latency_ms`, `reply_retries`, `error`).
- τ² logs each LLM request and response; our agent's `raw_data` on each agent turn shows
  `reply_attempts`, `reply_retries` and `rejected`.
