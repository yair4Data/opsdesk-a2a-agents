# Porting agent-evals to another system

**Implement**
- `TaskSource.run_episode(run_id, task_id, trial, seed) -> Episode` for your benchmark.
  Return `status=ERROR` for runs that ended without a verdict (timeouts, infrastructure);
  raise for anything unexpected, and the runner records it as an error episode.
  Set `cost_usd=None` when a model call's price is unknown: the runner then stops new
  episodes rather than trusting an unchecked budget.
- `TrajectoryStore` (`create_run`, `save_episode`, `finish_run`), or reuse
  `PostgresStore` / `MemoryStore`.

- Optional: a `ToolPlatform` (`opsdesk_contracts.tools`), to run τ²'s tool calls on your own
  services (`Tau2TaskSource(settings, platform)`).

**Settings:** `RunSettings` (task ids, trials, concurrency, cost cap, base seed). The
Postgres store takes a libpq connection string.

**Known coupling**
- `RunSettings.base_seed` derives trial seeds the way τ²'s batch runner does; any
  benchmark works, but the seed scheme is τ²'s.
- `Episode.reply_retries` assumes an agent that reports retries; leave it 0 otherwise.
- The Postgres schema has no migration tool yet: `create_schema()` only creates missing
  tables.
