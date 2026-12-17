# opsdesk-contracts

The one dependency every block shares: interfaces (`typing.Protocol`) and plain Pydantic
data models, nothing else.

Interfaces are added when a second implementation or a test fake needs them (the "rule of
two").

| Module | Contents | Used by |
|---|---|---|
| `evals` | `TaskSource`, `TrajectoryStore`; `EvalRun`, `Episode`, `Turn`, `ToolCallRecord`, `EpisodeStatus`, `RunStatus` | agent-evals ([doc](../../docs/components/agent-evals.md)) |
