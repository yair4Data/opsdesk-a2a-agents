# agent-evals (package)

Plays an agent over a benchmark, **N tasks × k trials**, stores every episode, and scores
the run: task success, pass^1..pass^k, tokens, cost (total and per success), latency p50/p95.

| Module | Role |
|---|---|
| [`core/runner.py`](../../packages/agent-evals/src/agent_evals/core/runner.py) | `run_eval`: jobs, semaphore, budget, error episodes. No vendor imports. |
| [`core/scorers.py`](../../packages/agent-evals/src/agent_evals/core/scorers.py) | `score(episodes) -> Scores`, `pass_hat_k`. Pure functions, no I/O. |
| [`adapters/tau2_source.py`](../../packages/agent-evals/src/agent_evals/adapters/tau2_source.py) | τ² as a `TaskSource`: judge override, one episode, `to_episode`; `route_tools` for platform mode. |
| [`adapters/postgres_store.py`](../../packages/agent-evals/src/agent_evals/adapters/postgres_store.py) + [`postgres_schema.sql`](../../packages/agent-evals/src/agent_evals/adapters/postgres_schema.sql) | Schema v1 and the store. |
| [`adapters/memory_store.py`](../../packages/agent-evals/src/agent_evals/adapters/memory_store.py) | The test fake. |
| [`opsdesk_contracts/evals.py`](../../packages/opsdesk-contracts/src/opsdesk_contracts/evals.py) | The ports and models the core depends on. |
| [`orchestrator/run_eval.py`](../../apps/orchestrator/src/orchestrator/run_eval.py) | Wiring: `.env`, git SHA, Ollama digests, agent registration, CLI. |

Design record: [ADR 0004](../adr/0004-eval-runner.md). Integration with τ²:
[ADR 0002](../adr/0002-tau2-integration.md), [ADR 0011](../adr/0011-platform-mode.md).

## Two modes: who runs the tools

| | `--mode benchmark` (default) | `--mode platform` |
|---|---|---|
| Tools run in | τ²'s environment, in this process | MCP servers → domain service |
| Needs | Ollama, Postgres | also `make up` and `AGENT_ORCHESTRATOR_CLIENT_SECRET` |
| User simulator, scoring | τ² | τ², unchanged |

```mermaid
sequenceDiagram
    participant T as τ² orchestrator
    participant R as route_tools
    participant P as platform (MCP → gRPC)
    participant E as τ² environment (reference)
    T->>R: tool call
    alt platform serves this tool
        R->>P: same call
        alt refused before running (bad arguments)
            P-->>R: error, marked rejected
            R-->>T: error, skipped by replay
        else
            R->>E: same call
            R->>R: same text and error flag? else ToolParityError
            R-->>T: the answer
        end
    else calculate, transfer_to_human_agents, unknown names
        R->>E: call
        E-->>T: the answer
    end
```

`make eval-smoke MODE=platform`. The run's `settings` record the mode.

> [!IMPORTANT]
> **Check the parts, not only the score.** Two runs can differ because the models did. If every
> tool answer is identical to τ²'s, the platform can't be the cause. So each call is compared as
> it happens, and a difference ends the episode as an *error*.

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

`make eval-smoke` is the fixed regression check: retail tasks `0`–`9`, k=1, the main local
model, stored with `config_name = 'smoke'`. It takes about 2 hours (roughly 12 minutes per
episode on the 27B model), so run it in the background or overnight. CI can't run it (no
GPU). Compare smoke runs only with each other: 10 tasks give a very wide margin of error.

> [!WARNING]
> **Keep the smoke task list fixed.** Its value is comparing runs over time. If you change
> the task ids, earlier smoke rows no longer compare with new ones.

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

> [!IMPORTANT]
> **pass^k, estimated from all n trials.** For a task with n verdicts and c successes,
> pass^k = C(c, k) / C(n, k): the share of all k-sized subsets of its trials that are all
> successes. The run's pass^k is the mean over tasks. With 3 of 4 solved: pass^1 = 0.75,
> pass^2 = 0.5, pass^3 = 0.25, pass^4 = 0. This is τ-bench's estimator; "did the first k
> trials all pass" would use less of the data and be noisier. pass^1 is the mean per-task
> success rate.

- **Which episodes count where (scorers):** success and pass^k use only episodes with a
  verdict. Tokens and cost add up all episodes, errors included (the spend happened).
  Latency uses only verdicts: an error's time is mostly the timeout that ended it.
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
> **A client library is part of the experiment.** LiteLLM 1.82.6 left the assistant's own
> `tool_calls` out of the history it sent to Ollama; 1.103.1 includes them. Same model, seed and
> prompt, but the model sees a different conversation from the first tool call on. The smoke run
> of 2026-12-17 used the old version, so it can't be compared with later runs. The sign was
> `tokens_in` differing on a turn whose stored conversation was identical.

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

> [!WARNING]
> **A task with fewer than k verdicts is left out of pass^k**, not counted as a failure.
> If errors leave some tasks short, pass^k is over fewer tasks than pass^1; compare the
> `errors` count before comparing two runs' pass^k.

> [!WARNING]
> **Task success (pooled) and pass^1 (mean per task) differ when errors are uneven.** With
> every task at the same number of verdicts they are equal.

## How to observe and test it

- The CLI prints a `scores:` block at the end of every run (`format_scores`).
- `make test`: scorers, runner, τ²-adapter and memory-store tests, no Docker or data needed.
- `make db-up && make test-db`: the Postgres store round trip against the real database.
- Watch a run: `docker compose exec postgres psql -U opsdesk -c "SELECT run_id, status,
  cost_usd FROM eval_run ORDER BY started_at DESC LIMIT 5"`; then episodes by
  `run_id` (`status`, `reward`, `latency_ms`, `reply_retries`, `error`).
- τ² logs each LLM request and response; our agent's `raw_data` on each agent turn shows
  `reply_attempts`, `reply_retries` and `rejected`.
