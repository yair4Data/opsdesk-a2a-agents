# opsdesk-contracts

The one dependency every block shares: interfaces (`typing.Protocol`) and plain Pydantic
data models, nothing else.

Empty for now. Interfaces are added when a second implementation or a test fake needs
them (the "rule of two"); the first ones (`TrajectoryStore`, `TaskSource`) arrive in
phase 1 with `agent-evals`.
