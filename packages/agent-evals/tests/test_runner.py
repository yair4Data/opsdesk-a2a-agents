from __future__ import annotations

import random
import threading
import time
from uuid import UUID

import pytest
from agent_evals.adapters.memory_store import MemoryStore
from agent_evals.core.runner import RunSettings, run_eval, trial_seeds
from opsdesk_contracts.evals import Episode, EpisodeStatus, EvalRun, RunStatus

Outcome = EpisodeStatus | Exception


class FakeSource:
    """Plays scripted outcomes per task id; records calls and peak concurrency."""

    def __init__(self, outcomes: dict[str, Outcome], cost: float | None = 0.0) -> None:
        self.outcomes = outcomes
        self.cost = cost
        self.calls: list[tuple[str, int, int]] = []
        self.in_flight = 0
        self.peak = 0
        self._lock = threading.Lock()

    def run_episode(self, run_id: UUID, task_id: str, trial: int, seed: int) -> Episode:
        with self._lock:
            self.calls.append((task_id, trial, seed))
            self.in_flight += 1
            self.peak = max(self.peak, self.in_flight)
        try:
            time.sleep(0.01)  # long enough for episodes to overlap when allowed
            outcome = self.outcomes.get(task_id, EpisodeStatus.SUCCESS)
            if isinstance(outcome, Exception):
                raise outcome
            return Episode(
                run_id=run_id,
                task_id=task_id,
                trial=trial,
                seed=seed,
                status=outcome,
                reward=1.0 if outcome is EpisodeStatus.SUCCESS else 0.0,
                cost_usd=self.cost,
            )
        finally:
            with self._lock:
                self.in_flight -= 1


def new_run(cap: float = 2.0) -> EvalRun:
    return EvalRun(
        git_sha="abc",
        config_name="test",
        domain="retail",
        agent_model="m",
        user_model="m",
        judge_model="m",
        cost_cap_usd=cap,
    )


async def test_plays_every_task_and_trial_trial_major_and_stores_them() -> None:
    source, store, run = FakeSource({}), MemoryStore(), new_run()
    settings = RunSettings(task_ids=["a", "b"], trials=2)

    summary = await run_eval(source, store, run, settings)

    seeds = trial_seeds(300, 2)
    assert source.calls == [
        ("a", 0, seeds[0]),
        ("b", 0, seeds[0]),
        ("a", 1, seeds[1]),
        ("b", 1, seeds[1]),
    ]
    assert summary.status is RunStatus.COMPLETED and summary.not_started == 0
    assert summary.count(EpisodeStatus.SUCCESS) == 4
    assert len(store.episodes) == 4
    assert all(e.latency_ms is not None for e in store.episodes)
    assert store.runs[run.run_id].status is RunStatus.COMPLETED
    assert store.run_cost[run.run_id] == 0.0


def test_trial_seeds_match_tau2_batch_runner() -> None:
    random.seed(300)  # what τ²'s run_tasks does
    expected = [random.randint(0, 1_000_000) for _ in range(4)]
    assert trial_seeds(300, 4) == expected


@pytest.mark.parametrize("concurrency", [1, 3])
async def test_concurrency_limit_is_respected(concurrency: int) -> None:
    source = FakeSource({})
    settings = RunSettings(task_ids=[str(i) for i in range(6)], concurrency=concurrency)
    await run_eval(source, MemoryStore(), new_run(), settings)
    assert source.peak == concurrency


async def test_crash_is_an_error_episode_and_the_run_goes_on() -> None:
    source = FakeSource({"b": TimeoutError("model call timed out")})
    store = MemoryStore()
    summary = await run_eval(source, store, new_run(), RunSettings(task_ids=["a", "b", "c"]))

    assert summary.status is RunStatus.COMPLETED
    crashed = next(e for e in store.episodes if e.task_id == "b")
    assert crashed.status is EpisodeStatus.ERROR
    assert crashed.error == "TimeoutError: model call timed out"
    assert crashed.cost_usd is None and crashed.reward is None
    assert summary.count(EpisodeStatus.SUCCESS) == 2
    assert summary.cost_usd == 0.0  # the crash's unknown cost doesn't stop the run


async def test_cost_cap_stops_new_episodes_once_passed() -> None:
    source = FakeSource({}, cost=1.0)
    settings = RunSettings(task_ids=["a", "b", "c", "d"], cost_cap_usd=1.5)
    store = MemoryStore()
    run = new_run(cap=1.5)

    summary = await run_eval(source, store, run, settings)

    # a: spent 1.0 (under the cap) -> b starts: spent 2.0 (over) -> c, d never start
    assert [c[0] for c in source.calls] == ["a", "b"]
    assert summary.status is RunStatus.STOPPED_ON_BUDGET and summary.not_started == 2
    assert summary.cost_usd == 2.0
    assert store.runs[run.run_id].status is RunStatus.STOPPED_ON_BUDGET


async def test_unknown_cost_of_a_scored_episode_stops_the_run() -> None:
    source = FakeSource({}, cost=None)
    summary = await run_eval(source, MemoryStore(), new_run(), RunSettings(task_ids=["a", "b"]))
    assert [c[0] for c in source.calls] == ["a"]
    assert summary.status is RunStatus.STOPPED_ON_BUDGET and summary.cost_usd is None


async def test_store_failure_marks_the_run_failed_and_raises() -> None:
    class BrokenStore(MemoryStore):
        def save_episode(self, episode: Episode) -> None:
            raise ConnectionError("database went away")

    store, run = BrokenStore(), new_run()
    with pytest.raises(ConnectionError):
        await run_eval(FakeSource({}), store, run, RunSettings(task_ids=["a"]))
    assert store.runs[run.run_id].status is RunStatus.FAILED
