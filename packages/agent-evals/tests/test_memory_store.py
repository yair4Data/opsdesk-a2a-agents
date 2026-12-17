from __future__ import annotations

import pytest
from agent_evals.adapters.memory_store import MemoryStore
from opsdesk_contracts.evals import Episode, EpisodeStatus, EvalRun


def test_rejects_duplicate_episode_and_unknown_run() -> None:
    store = MemoryStore()
    run = EvalRun(
        git_sha="a",
        config_name="c",
        domain="d",
        agent_model="m",
        user_model="m",
        judge_model="m",
        cost_cap_usd=1.0,
    )
    store.create_run(run)
    episode = Episode(run_id=run.run_id, task_id="0", trial=0, seed=1, status=EpisodeStatus.SUCCESS)
    store.save_episode(episode)
    with pytest.raises(ValueError, match="already saved"):
        store.save_episode(episode.model_copy(update={"episode_id": None}))
    with pytest.raises(ValueError, match="unknown run"):
        store.save_episode(
            Episode(
                run_id=episode.episode_id,
                task_id="0",
                trial=0,
                seed=1,
                status=EpisodeStatus.SUCCESS,
            )
        )
