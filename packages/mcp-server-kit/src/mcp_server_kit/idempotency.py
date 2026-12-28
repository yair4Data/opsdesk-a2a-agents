"""Run a write at most once per (episode, idempotency key); retries get the first result.

A network can fail after the work is done and before the caller hears back, so the caller
retries. The key is claimed before the write and the result recorded after it. A claim with
no result means the write may or may not have happened, so it is never run again.
"""

from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Protocol

import anyio
from mcp.shared.exceptions import MCPError
from mcp_types import INTERNAL_ERROR, INVALID_PARAMS
from pydantic import BaseModel

from mcp_server_kit.audit import hash_arguments


class ToolOutcome(BaseModel):
    """What the agent sees. `is_error` means the tool said no, not that the platform failed."""

    text: str
    is_error: bool = False
    rejected: bool = False  # refused before the tool ran (bad arguments); implies is_error


class StoredCall(BaseModel):
    fingerprint: str
    outcome: str | None  # a ToolOutcome as JSON; None: claimed, no result recorded


class IdempotencyStore(Protocol):
    async def claim(self, episode_id: str, key: str, fingerprint: str) -> StoredCall | None:
        """Claim the key atomically. None: it was new and is now the caller's."""
        ...

    async def complete(self, episode_id: str, key: str, outcome: str) -> None: ...

    async def ping(self) -> bool: ...


async def run_once(
    store: IdempotencyStore,
    episode_id: str,
    key: str,
    tool: str,
    arguments: Mapping[str, Any],
    execute: Callable[[], Awaitable[ToolOutcome]],
) -> ToolOutcome:
    fingerprint = hash_arguments(tool, arguments)
    earlier = await store.claim(episode_id, key, fingerprint)
    if earlier is not None:
        if earlier.fingerprint != fingerprint:
            raise MCPError(INVALID_PARAMS, "idempotency key already used for a different call")
        if earlier.outcome is None:
            raise MCPError(
                INTERNAL_ERROR,
                "an earlier call with this idempotency key has no recorded result: it may still "
                "be running or may have been applied. Read the current state before trying again",
            )
        return ToolOutcome.model_validate_json(earlier.outcome)
    # Shielded: a caller that gives up must not stop the result being recorded for its retry.
    # The backend's deadline bounds how long this can take.
    with anyio.CancelScope(shield=True):
        outcome = await execute()
        await store.complete(episode_id, key, outcome.model_dump_json())
    return outcome
