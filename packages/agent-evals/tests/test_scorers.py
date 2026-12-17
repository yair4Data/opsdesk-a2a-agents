from __future__ import annotations

from uuid import uuid4

import pytest
from agent_evals.core.scorers import pass_hat_k, score
from opsdesk_contracts.evals import Episode, EpisodeStatus

S, F, E = EpisodeStatus.SUCCESS, EpisodeStatus.FAILURE, EpisodeStatus.ERROR
RUN = uuid4()


def ep(task: str, trial: int, status: EpisodeStatus, **kw: object) -> Episode:
    return Episode(run_id=RUN, task_id=task, trial=trial, seed=0, status=status, **kw)  # type: ignore[arg-type]


def test_pass_hat_k_falls_as_k_grows() -> None:
    # 3 of 4 trials solved: pass^k = C(3,k) / C(4,k).
    results = {"a": [True, True, True, False]}
    assert [pass_hat_k(results, k) for k in (1, 2, 3, 4)] == [0.75, 0.5, 0.25, 0.0]


def test_pass_hat_k_is_the_mean_over_tasks() -> None:
    results = {"a": [True, True], "b": [True, False]}
    assert pass_hat_k(results, 1) == 0.75
    assert pass_hat_k(results, 2) == 0.5  # a: 1, b: 0


def test_tasks_with_fewer_than_k_trials_are_left_out() -> None:
    results = {"a": [True, True], "b": [False]}
    assert pass_hat_k(results, 2) == 1.0
    assert pass_hat_k({"b": [False]}, 2) is None


def test_errors_are_counted_apart_from_failures() -> None:
    scores = score([ep("a", 0, S), ep("a", 1, E), ep("b", 0, F), ep("b", 1, F)])
    assert (scores.episodes, scores.errors, scores.successes) == (4, 1, 1)
    assert scores.success_rate == pytest.approx(1 / 3)
    # Task a has one verdict, so only task b counts for k=2.
    assert scores.pass_hat_k == {1: 0.5, 2: 0.0}


def test_cost_tokens_and_latency() -> None:
    scores = score(
        [
            ep("a", 0, S, cost_usd=0.25, tokens_in=100, tokens_out=10, latency_ms=1000),
            ep("b", 0, S, cost_usd=0.25, tokens_in=200, tokens_out=20, latency_ms=3000),
            ep("c", 0, F, cost_usd=0.5, latency_ms=2000),
            ep("d", 0, E, cost_usd=0.0, tokens_in=50, latency_ms=600_000),  # a timeout
        ]
    )
    assert (scores.tokens_in, scores.tokens_out) == (350, 30)  # errors' spend counts
    assert scores.cost_usd == 1.0
    assert scores.cost_per_success_usd == 0.5
    assert scores.latency_p50_ms == 2000  # the timed-out error is left out
    assert scores.latency_p95_ms == pytest.approx(2900)


def test_one_unknown_cost_makes_the_total_unknown() -> None:
    scores = score([ep("a", 0, S, cost_usd=0.1), ep("b", 0, E, cost_usd=None)])
    assert scores.cost_usd is None
    assert scores.cost_per_success_usd is None


def test_no_successes_or_no_episodes_give_none_not_a_crash() -> None:
    assert score([ep("a", 0, F, cost_usd=0.1)]).cost_per_success_usd is None
    empty = score([])
    assert (empty.success_rate, empty.pass_hat_k, empty.latency_p50_ms) == (None, {}, None)
    assert empty.cost_usd == 0
