"""In-memory `TrajectoryStore`: for tests and dry runs. Nothing survives the process."""

from __future__ import annotations

from uuid import UUID

from opsdesk_contracts.evals import Episode, EvalRun, RunStatus


class MemoryStore:
    def __init__(self) -> None:
        self.runs: dict[UUID, EvalRun] = {}
        self.run_cost: dict[UUID, float | None] = {}
        self.episodes: list[Episode] = []

    def create_run(self, run: EvalRun) -> None:
        if run.run_id in self.runs:
            raise ValueError(f"run {run.run_id} already exists")
        self.runs[run.run_id] = run.model_copy()

    def save_episode(self, episode: Episode) -> None:
        if episode.run_id not in self.runs:
            raise ValueError(f"unknown run {episode.run_id}")
        key = (episode.run_id, episode.task_id, episode.trial)
        if any((e.run_id, e.task_id, e.trial) == key for e in self.episodes):
            raise ValueError(f"episode {key} already saved")  # same rule as Postgres' UNIQUE
        self.episodes.append(episode.model_copy(deep=True))

    def finish_run(self, run_id: UUID, status: RunStatus, cost_usd: float | None) -> None:
        self.runs[run_id] = self.runs[run_id].model_copy(update={"status": status})
        self.run_cost[run_id] = cost_usd
