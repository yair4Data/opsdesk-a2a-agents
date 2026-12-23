"""Postgres `IdempotencyStore`, shared by every replica.

The primary key makes the claim atomic: of two concurrent calls with one key, one inserts.
"""

import psycopg

from mcp_server_kit.idempotency import StoredCall

# shortcut: rows are kept forever; add expiry by created_at before long-running deployments.
_SCHEMA = """CREATE TABLE IF NOT EXISTS tool_idempotency (
  episode_id  text NOT NULL,
  key         text NOT NULL,
  fingerprint text NOT NULL,   -- sha256 of tool name and arguments
  outcome     text,            -- NULL: claimed, no result recorded
  created_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (episode_id, key)
)"""


class PostgresIdempotencyStore:
    def __init__(self, conninfo: str) -> None:
        self._conninfo = conninfo

    async def _connect(self) -> psycopg.AsyncConnection:
        # shortcut: a connection per operation (only writes and readiness use it), so a
        # database restart needs no recovery code; pool them if load tests show the cost.
        return await psycopg.AsyncConnection.connect(
            self._conninfo, autocommit=True, connect_timeout=2
        )

    async def create_schema(self) -> None:
        async with await self._connect() as conn, conn.transaction():
            # Replicas starting together would otherwise race on CREATE TABLE IF NOT EXISTS.
            await conn.execute("SELECT pg_advisory_xact_lock(hashtext('tool_idempotency'))")
            await conn.execute(_SCHEMA)

    async def claim(self, episode_id: str, key: str, fingerprint: str) -> StoredCall | None:
        async with await self._connect() as conn:
            inserted = await conn.execute(
                "INSERT INTO tool_idempotency (episode_id, key, fingerprint) "
                "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (episode_id, key, fingerprint),
            )
            if inserted.rowcount == 1:
                return None
            cursor = await conn.execute(
                "SELECT fingerprint, outcome FROM tool_idempotency "
                "WHERE episode_id = %s AND key = %s",
                (episode_id, key),
            )
            row = await cursor.fetchone()
        assert row is not None  # nothing deletes rows
        return StoredCall(fingerprint=row[0], outcome=row[1])

    async def complete(self, episode_id: str, key: str, outcome: str) -> None:
        async with await self._connect() as conn:
            await conn.execute(
                "UPDATE tool_idempotency SET outcome = %s WHERE episode_id = %s AND key = %s",
                (outcome, episode_id, key),
            )

    async def ping(self) -> bool:
        try:
            async with await self._connect() as conn:
                await conn.execute("SELECT 1 FROM tool_idempotency LIMIT 1")
        except psycopg.Error:
            return False
        return True
