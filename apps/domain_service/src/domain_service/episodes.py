"""One isolated τ² retail environment per episode, and tool calls against it."""

import threading
import uuid
from dataclasses import dataclass

from tau2.data_model.message import ToolCall
from tau2.domains.retail.data_model import RetailDB
from tau2.domains.retail.environment import get_environment
from tau2.environment.environment import Environment


class EpisodeExistsError(Exception):
    pass


class UnknownEpisodeError(Exception):
    pass


@dataclass(frozen=True)
class ToolResult:
    """τ²'s tool output exactly as its own environment records it (ADR 0005)."""

    content: str
    error: bool


class EpisodeStore:
    """Per-episode copies of a base retail database.

    The base is loaded once; `start` deep-copies it (τ²'s `get_environment(db=...)`), so
    episodes never see each other's writes.
    """

    def __init__(self, base_db: RetailDB) -> None:
        self._base_db = base_db
        self._envs: dict[str, Environment] = {}
        # shortcut: one lock serializes every call (tools take microseconds); upgrade to a
        # lock per episode if load tests (phase 6) show contention.
        self._lock = threading.Lock()

    def start(self, episode_id: str) -> None:
        # Deep copy, outside the lock. Tools never read the policy text; passing one keeps
        # τ² from opening its policy file.
        env = get_environment(db=self._base_db, policy="")
        with self._lock:
            if episode_id in self._envs:
                raise EpisodeExistsError(episode_id)
            self._envs[episode_id] = env

    def end(self, episode_id: str) -> None:
        with self._lock:
            self._envs.pop(episode_id, None)

    def call(self, episode_id: str, tool: str, arguments: dict[str, object]) -> ToolResult:
        """Run one τ² tool through τ²'s own `Environment.get_response`.

        That is the same code path benchmark mode uses, so the output string (including
        the `"Error: ..."` text on failure) is byte-identical to what replay expects.
        """
        with self._lock:
            env = self._envs.get(episode_id)
            if env is None:
                raise UnknownEpisodeError(episode_id)
            message = env.get_response(
                ToolCall(
                    id=uuid.uuid4().hex,
                    name=tool,
                    arguments=arguments,
                    requestor="assistant",
                )
            )
        return ToolResult(content=message.content, error=bool(message.error))
