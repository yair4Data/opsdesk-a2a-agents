"""The eval runner: N tasks x k trials, a concurrency limit, a cost cap, every episode stored.

It knows nothing about τ²-bench, LangGraph or Postgres: it plays episodes through a
`TaskSource` and keeps them in a `TrajectoryStore` (ports in `opsdesk_contracts.evals`).

FLOW
1. `store.create_run(run)`: the run's fixed conditions are recorded before anything plays.
2. Every (task, trial) pair becomes a job, trial-major: all tasks of trial 0 first, so a
   run cut short by the cost cap still covers each task once before repeating any.
3. Each job waits for the semaphore (at most `concurrency` episodes in flight), then checks
   the budget, then plays its episode in a worker thread (benchmarks are blocking code).
4. Each finished episode is saved at once, and its cost is added to the run's spend.
5. `store.finish_run(...)`: completed, stopped on budget, or failed.
"""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field
from uuid import UUID

from opsdesk_contracts.evals import (
    Episode,
    EpisodeStatus,
    EvalRun,
    RunStatus,
    TaskSource,
    TrajectoryStore,
)
from pydantic import BaseModel, Field


class RunSettings(BaseModel):
    task_ids: list[str] = Field(min_length=1)
    trials: int = Field(default=1, ge=1, description="k: plays per task")
    concurrency: int = Field(default=1, ge=1, description="episodes in flight at once")
    cost_cap_usd: float = Field(default=2.0, ge=0, description="plan section 10")
    base_seed: int = Field(default=300, description="trial seeds are derived from it")


@dataclass
class RunSummary:
    run_id: UUID
    status: RunStatus
    cost_usd: float | None
    episodes: list[Episode] = field(default_factory=list)
    not_started: int = 0  # jobs skipped because the budget ran out

    def count(self, status: EpisodeStatus) -> int:
        return sum(e.status == status for e in self.episodes)


def trial_seeds(base_seed: int, trials: int) -> list[int]:
    """One seed per trial, shared by every task in that trial.

    Same derivation as τ²'s own batch runner (`random.seed(seed)` then one `randint` per
    trial), so a run here and `tau2 run --seed <base_seed>` play the same seeds.
    """
    rng = random.Random(base_seed)
    return [rng.randint(0, 1_000_000) for _ in range(trials)]


class _Budget:
    """Spend so far, and whether new episodes may start.

    Only touched from the event loop thread, so it needs no lock.
    """

    def __init__(self, cap_usd: float) -> None:
        self.cap_usd = cap_usd
        self.spent_usd: float | None = 0.0  # None once any episode's cost is unknown

    @property
    def exhausted(self) -> bool:
        # Unknown spend counts as exhausted: a cap you can't check doesn't protect you.
        return self.spent_usd is None or self.spent_usd > self.cap_usd

    def add(self, cost_usd: float | None) -> None:
        if cost_usd is None or self.spent_usd is None:
            self.spent_usd = None
        else:
            self.spent_usd += cost_usd


async def run_eval(
    source: TaskSource, store: TrajectoryStore, run: EvalRun, settings: RunSettings
) -> RunSummary:
    """Play every (task, trial) once and store each episode. See the module docstring."""
    # Step 1: record the run's conditions (models, digests, settings, cap) BEFORE playing,
    # so even a run that crashes on its first episode leaves a row saying what was tried.
    store.create_run(run)

    # Step 2: plan the jobs. trials=2, tasks=[a, b] gives [(a,0), (b,0), (a,1), (b,1)]:
    # trial-major, so a run stopped early by the budget has still covered every task once.
    # Every task in the same trial shares that trial's seed (τ²'s convention).
    seeds = trial_seeds(settings.base_seed, settings.trials)
    jobs = [(task, trial) for trial in range(settings.trials) for task in settings.task_ids]

    # Shared state for all jobs. It's only touched on the event loop thread (never inside
    # the worker threads), so no locks are needed: asyncio runs one coroutine at a time,
    # switching only at `await`.
    semaphore = asyncio.Semaphore(settings.concurrency)  # at most N episodes in flight
    budget = _Budget(settings.cost_cap_usd)
    summary = RunSummary(run_id=run.run_id, status=RunStatus.RUNNING, cost_usd=0.0)

    # Step 3: one coroutine per job. All of them are created at once (gather, below), but
    # the semaphore lets only `concurrency` of them past `async with` at a time; the rest
    # wait in line there, in job order.
    async def play(task_id: str, trial: int) -> None:
        async with semaphore:
            # Checked only after getting a slot: episodes that finished while this job
            # waited have already been added to the spend.
            if budget.exhausted:
                summary.not_started += 1
                return
            # The episode runs here. `await` hands control back to the event loop while
            # the worker thread plays it, so other jobs can start or finish meanwhile.
            # `_play_one` never raises for a benchmark crash: it returns an ERROR episode.
            episode = await _play_one(source, run.run_id, task_id, trial, seeds[trial])
            # Step 4: store it and count its cost. Both happen before this job releases
            # its semaphore slot, so the next job's budget check sees this spend.
            store.save_episode(episode)  # saved before the next job can start
            if episode.status is EpisodeStatus.ERROR and episode.cost_usd is None:
                # A crash loses the partial episode's cost (at most one episode's worth).
                # Stopping the whole run for that would let one timeout end a free local
                # run, so it counts as 0 here; the stored row still says "unknown".
                budget.add(0.0)
            else:
                budget.add(episode.cost_usd)
            summary.episodes.append(episode)

    try:
        # Start every job's coroutine and wait until all have finished (or were skipped
        # by the budget check). The semaphore, not gather, limits how many play at once.
        await asyncio.gather(*(play(task, trial) for task, trial in jobs))
    except BaseException:
        # The runner itself broke (store down, Ctrl-C): say so in the run row, then re-raise.
        store.finish_run(run.run_id, RunStatus.FAILED, budget.spent_usd)
        raise
    # Step 5: close the run. Any job skipped by the budget means the run didn't finish
    # its plan; the stored row says so, and why.
    summary.status = RunStatus.STOPPED_ON_BUDGET if summary.not_started else RunStatus.COMPLETED
    summary.cost_usd = budget.spent_usd
    store.finish_run(run.run_id, summary.status, summary.cost_usd)
    return summary


async def _play_one(
    source: TaskSource, run_id: UUID, task_id: str, trial: int, seed: int
) -> Episode:
    start = time.perf_counter()
    try:
        # The benchmark is blocking code; a worker thread keeps the event loop free to
        # start and collect the other episodes.
        episode = await asyncio.to_thread(source.run_episode, run_id, task_id, trial, seed)
    except Exception as exc:
        # A crash is an ERROR, not a FAILURE: the agent wasn't scored, so it must not
        # count against pass^k (ADR 0002). The cost of the partial episode is unknown.
        episode = Episode(
            run_id=run_id,
            task_id=task_id,
            trial=trial,
            seed=seed,
            status=EpisodeStatus.ERROR,
            error=f"{type(exc).__name__}: {exc}",
            cost_usd=None,
        )
    # Measured here, around the whole episode, so success, failure and error episodes all
    # get a wall-clock time from the same clock.
    episode.latency_ms = round((time.perf_counter() - start) * 1000)
    return episode
