"""Scorers v1: turn a run's episodes into the numbers a results table reports.

Pure functions over `Episode`s, so they score a run just finished (`RunSummary.episodes`)
or one loaded back from a store, the same way.

Which episodes count where:
- Task success and pass^k use only episodes with a verdict (success or failure). An error
  (timeout, crash) says nothing about the agent, so it is counted apart, never as a failure.
- Tokens and cost add up every episode, errors included: the spend happened either way.
- Latency uses only episodes with a verdict: an error's wall-clock time is mostly the
  timeout that ended it, not how fast the agent works.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Iterable
from math import comb

from opsdesk_contracts.evals import Episode, EpisodeStatus
from pydantic import BaseModel


class Scores(BaseModel):
    episodes: int
    errors: int  # episodes with no verdict; excluded from success and pass^k
    successes: int
    success_rate: float | None  # successes / episodes with a verdict
    pass_hat_k: dict[int, float]  # k -> pass^k, for k = 1 .. most verdicts on any task
    tokens_in: int
    tokens_out: int
    cost_usd: float | None  # None if any episode's cost is unknown
    cost_per_success_usd: float | None
    latency_p50_ms: float | None
    latency_p95_ms: float | None


def pass_hat_k(results: dict[str, list[bool]], k: int) -> float | None:
    """pass^k: the chance that k trials of a task, drawn from those played, ALL succeed.

    Per task with n trials and c successes, that is C(c, k) / C(n, k) (τ-bench's unbiased
    estimator); the score is the mean over tasks. Tasks with fewer than k trials can't say
    anything about k trials and are left out. None if no task has k trials.
    """
    per_task = [comb(sum(r), k) / comb(len(r), k) for r in results.values() if len(r) >= k]
    return sum(per_task) / len(per_task) if per_task else None


def score(episodes: Iterable[Episode]) -> Scores:
    episodes = list(episodes)
    judged = [e for e in episodes if e.status is not EpisodeStatus.ERROR]
    results: dict[str, list[bool]] = defaultdict(list)
    for e in judged:
        results[e.task_id].append(e.status is EpisodeStatus.SUCCESS)

    successes = sum(e.status is EpisodeStatus.SUCCESS for e in judged)
    max_k = max((len(r) for r in results.values()), default=0)
    pass_hat = {k: p for k in range(1, max_k + 1) if (p := pass_hat_k(results, k)) is not None}

    costs = [e.cost_usd for e in episodes]
    cost = None if None in costs else sum(c for c in costs if c is not None)

    latencies = [e.latency_ms for e in judged if e.latency_ms is not None]
    return Scores(
        episodes=len(episodes),
        errors=len(episodes) - len(judged),
        successes=successes,
        success_rate=successes / len(judged) if judged else None,
        pass_hat_k=pass_hat,
        tokens_in=sum(e.tokens_in for e in episodes),
        tokens_out=sum(e.tokens_out for e in episodes),
        cost_usd=cost,
        cost_per_success_usd=cost / successes if cost is not None and successes else None,
        latency_p50_ms=statistics.median(latencies) if latencies else None,
        latency_p95_ms=_p95(latencies),
    )


def _p95(values: list[int]) -> float | None:
    if len(values) < 2:
        return float(values[0]) if values else None
    # "inclusive": interpolate between observed values, never beyond the slowest one.
    return statistics.quantiles(values, n=20, method="inclusive")[-1]
