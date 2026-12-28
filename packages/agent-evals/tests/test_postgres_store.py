"""Runs only against a real Postgres: `make db-up`, then set OPSDESK_TEST_DATABASE_URL."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from opsdesk_contracts.evals import (
    Episode,
    EpisodeStatus,
    EvalRun,
    RunStatus,
    ToolCallRecord,
    Turn,
)

DSN = os.environ.get("OPSDESK_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="OPSDESK_TEST_DATABASE_URL not set")


@pytest.fixture
def store() -> Iterator[object]:
    from agent_evals.adapters.postgres_store import PostgresStore

    assert DSN is not None
    s = PostgresStore(DSN)
    s.create_schema()
    s.create_schema()  # idempotent
    yield s
    s.close()


def test_round_trip(store: object) -> None:
    import psycopg
    from agent_evals.adapters.postgres_store import PostgresStore

    assert isinstance(store, PostgresStore)
    run = EvalRun(
        git_sha="abc",
        config_name="test",
        domain="retail",
        agent_model="m",
        user_model="m",
        judge_model="j",
        model_digests={"m": "sha256:1"},
        settings={"trials": 1},
        cost_cap_usd=2.0,
    )
    store.create_run(run)
    ok = Episode(
        run_id=run.run_id,
        task_id="0",
        trial=0,
        seed=1,
        status=EpisodeStatus.SUCCESS,
        reward=1.0,
        cost_usd=0.0,
        latency_ms=1200,
        tokens_in=10,
        tokens_out=2,
        turns=[
            Turn(turn_idx=0, role="user", content={"content": "hi"}),
            Turn(
                turn_idx=1,
                role="agent",
                agent_name="billing",
                content={"tool_calls": []},
                tokens_in=10,
            ),
        ],
        tool_calls=[ToolCallRecord(turn_idx=1, tool_name="get_order", args={"id": 1}, status="ok")],
    )
    crashed = Episode(
        run_id=run.run_id, task_id="1", trial=0, seed=1, status=EpisodeStatus.ERROR, error="boom"
    )
    store.save_episode(ok)
    store.save_episode(crashed)
    store.finish_run(run.run_id, RunStatus.COMPLETED, 0.0)

    assert DSN is not None
    with psycopg.connect(DSN) as conn:
        status, judge, digests = conn.execute(
            "SELECT status, judge_model, model_digests FROM eval_run WHERE run_id = %s",
            (run.run_id,),
        ).fetchone()  # type: ignore[misc]
        assert (status, judge, digests) == ("completed", "j", {"m": "sha256:1"})
        rows = conn.execute(
            "SELECT task_id, status, success FROM episode WHERE run_id = %s ORDER BY task_id",
            (run.run_id,),
        ).fetchall()
        # `success` is generated from status: NULL for errors, never a fake False
        assert rows == [("0", "success", True), ("1", "error", None)]
        assert conn.execute(
            "SELECT agent_name FROM turn WHERE episode_id = %s ORDER BY turn_idx", (ok.episode_id,)
        ).fetchall() == [(None,), ("billing",)]
        assert conn.execute(
            "SELECT tool_name, args FROM tool_call WHERE episode_id = %s", (ok.episode_id,)
        ).fetchone() == ("get_order", {"id": 1})

    # the same (run, task, trial) can't be stored twice
    with pytest.raises(psycopg.errors.UniqueViolation):
        store.save_episode(ok.model_copy(update={"episode_id": crashed.run_id}))
