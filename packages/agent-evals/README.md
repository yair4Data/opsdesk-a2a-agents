# agent-evals

Runs an agent over a benchmark: **N tasks × k trials**, at most `concurrency` episodes at a
time, stopping new episodes once spend passes a cost cap, and storing every episode
(turns and tool calls included). Crashed and timed-out episodes are recorded as
**errors**, apart from failures, so they never count against pass^k.

| Module | What | Depends on |
|---|---|---|
| `core/runner.py` | `run_eval`, `RunSettings`, `trial_seeds` | `opsdesk-contracts` only |
| `core/scorers.py` | `score` (success, pass^k, tokens, cost, latency), `pass_hat_k` | `opsdesk-contracts` only |
| `adapters/tau2_source.py` | τ²-bench as a `TaskSource` (extra `tau2`) | τ²-bench v2.0.0 |
| `adapters/postgres_store.py` | `TrajectoryStore` on Postgres, schema v1 (extra `postgres`) | psycopg 3 |
| `adapters/memory_store.py` | `TrajectoryStore` in memory, for tests | - |

The ports (`TaskSource`, `TrajectoryStore`) and the data models (`EvalRun`, `Episode`,
`Turn`, `ToolCallRecord`) live in `opsdesk_contracts.evals`. An import-linter contract keeps
`agent_evals.core` free of `tau2`, `langgraph` and `psycopg`.

## Usage

```python
import asyncio
from agent_evals.adapters.memory_store import MemoryStore
from agent_evals.core.runner import RunSettings, run_eval
from opsdesk_contracts.evals import EvalRun

source = MyTaskSource()  # anything with run_episode(run_id, task_id, trial, seed)
store = MemoryStore()  # or PostgresStore(dsn) after store.create_schema()
run = EvalRun(
    git_sha="abc123",
    config_name="baseline",
    domain="retail",
    agent_model="m",
    user_model="m",
    judge_model="m",
    cost_cap_usd=2.0,
)
summary = asyncio.run(run_eval(source, store, run, RunSettings(task_ids=["0", "1"], trials=4)))
print(summary.status, score(summary.episodes).pass_hat_k)  # from agent_evals.core.scorers
```

Tests: `uv run pytest packages/agent-evals`, no Docker and no τ² data needed. The Postgres
store test runs only when `OPSDESK_TEST_DATABASE_URL` is set (`make db-up` first).

Design and pitfalls: [docs/components/agent-evals.md](../../docs/components/agent-evals.md).
