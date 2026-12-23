"""In-memory `IdempotencyStore` for tests: one process, forgotten on restart."""

from mcp_server_kit.idempotency import StoredCall


class MemoryIdempotencyStore:
    def __init__(self) -> None:
        self._calls: dict[tuple[str, str], StoredCall] = {}

    async def claim(self, episode_id: str, key: str, fingerprint: str) -> StoredCall | None:
        earlier = self._calls.get((episode_id, key))
        if earlier is None:
            self._calls[episode_id, key] = StoredCall(fingerprint=fingerprint, outcome=None)
        return earlier

    async def complete(self, episode_id: str, key: str, outcome: str) -> None:
        self._calls[episode_id, key].outcome = outcome

    async def ping(self) -> bool:
        return True
