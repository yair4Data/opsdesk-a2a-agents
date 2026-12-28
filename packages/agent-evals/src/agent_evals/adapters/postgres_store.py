"""Postgres `TrajectoryStore` (schema: `postgres_schema.sql`, plan section 9).

One episode is written in one transaction: the episode row, its turns and its tool calls
appear together or not at all, so a crash mid-write never leaves half an episode.
"""

from __future__ import annotations

from importlib.resources import files
from uuid import UUID

import psycopg
from opsdesk_contracts.evals import Episode, EvalRun, RunStatus
from psycopg.types.json import Jsonb


class PostgresStore:
    def __init__(self, conninfo: str) -> None:
        # e.g. "postgresql://opsdesk:<password>@localhost:5432/opsdesk"
        self._conn = psycopg.connect(conninfo)

    def close(self) -> None:
        self._conn.close()

    def create_schema(self) -> None:
        """Create the tables if they don't exist (idempotent)."""
        sql = files("agent_evals.adapters").joinpath("postgres_schema.sql").read_text()
        with self._conn.transaction(), self._conn.cursor() as cur:
            # no parameters, so psycopg sends it as one multi-statement simple query
            cur.execute(sql.encode())

    def create_run(self, run: EvalRun) -> None:
        with self._conn.transaction():
            self._conn.execute(
                """INSERT INTO eval_run (run_id, git_sha, config_name, domain, agent_model,
                     user_model, judge_model, model_digests, settings, cost_cap_usd, status,
                     started_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    run.run_id,
                    run.git_sha,
                    run.config_name,
                    run.domain,
                    run.agent_model,
                    run.user_model,
                    run.judge_model,
                    Jsonb(run.model_digests),
                    Jsonb(run.settings),
                    run.cost_cap_usd,
                    run.status.value,
                    run.started_at,
                ),
            )

    def save_episode(self, episode: Episode) -> None:
        e = episode
        with self._conn.transaction(), self._conn.cursor() as cur:
            cur.execute(
                """INSERT INTO episode (episode_id, run_id, task_id, trial, seed, status,
                     reward, termination_reason, error, cost_usd, latency_ms, tokens_in,
                     tokens_out, reply_retries, trace_id)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    e.episode_id,
                    e.run_id,
                    e.task_id,
                    e.trial,
                    e.seed,
                    e.status.value,
                    e.reward,
                    e.termination_reason,
                    e.error,
                    e.cost_usd,
                    e.latency_ms,
                    e.tokens_in,
                    e.tokens_out,
                    e.reply_retries,
                    e.trace_id,
                ),
            )
            cur.executemany(
                """INSERT INTO turn (episode_id, turn_idx, role, agent_name, content,
                     tokens_in, tokens_out)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                [
                    (
                        e.episode_id,
                        t.turn_idx,
                        t.role,
                        t.agent_name,
                        Jsonb(t.content),
                        t.tokens_in,
                        t.tokens_out,
                    )
                    for t in e.turns
                ],
            )
            cur.executemany(
                """INSERT INTO tool_call (episode_id, turn_idx, tool_name, args,
                     idempotency_key, status, latency_ms)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                [
                    (
                        e.episode_id,
                        c.turn_idx,
                        c.tool_name,
                        Jsonb(c.args),
                        c.idempotency_key,
                        c.status,
                        c.latency_ms,
                    )
                    for c in e.tool_calls
                ],
            )

    def finish_run(self, run_id: UUID, status: RunStatus, cost_usd: float | None) -> None:
        with self._conn.transaction():
            self._conn.execute(
                "UPDATE eval_run SET status = %s, cost_usd = %s, finished_at = now() "
                "WHERE run_id = %s",
                (status.value, cost_usd, run_id),
            )
