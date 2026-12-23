"""Runs only against a real Postgres: `make db-up`, then `make test-db`."""

import asyncio
import os
import uuid

import pytest
from mcp_server_kit import StoredCall
from mcp_server_kit.adapters.postgres_idempotency import PostgresIdempotencyStore

DSN = os.environ.get("OPSDESK_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="OPSDESK_TEST_DATABASE_URL not set")


async def test_one_of_concurrent_claims_wins_and_the_result_is_replayed() -> None:
    assert DSN
    store = PostgresIdempotencyStore(DSN)
    await asyncio.gather(store.create_schema(), store.create_schema())  # replicas starting
    episode = uuid.uuid4().hex
    claims = await asyncio.gather(*(store.claim(episode, "k", "f") for _ in range(5)))
    assert claims.count(None) == 1
    assert claims.count(StoredCall(fingerprint="f", outcome=None)) == 4
    await store.complete(episode, "k", "done")
    assert await store.claim(episode, "k", "f") == StoredCall(fingerprint="f", outcome="done")
    assert await store.ping()
