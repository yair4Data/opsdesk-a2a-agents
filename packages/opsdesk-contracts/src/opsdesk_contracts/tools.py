"""Running an agent's tool calls somewhere: the port between an episode and a tool platform."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import AbstractContextManager
from typing import Any, Protocol

from pydantic import BaseModel


class ToolReply(BaseModel):
    """What the agent sees. A platform failure is an exception, never a reply."""

    text: str
    is_error: bool = False  # the tool said no
    rejected: bool = False  # refused before the tool ran, so no state changed


class ToolSession(Protocol):
    """The tools of one running episode."""

    @property
    def tool_names(self) -> frozenset[str]: ...

    def call(self, name: str, arguments: Mapping[str, Any]) -> ToolReply: ...


class ToolPlatform(Protocol):
    def episode(self, episode_id: str) -> AbstractContextManager[ToolSession]:
        """Fresh domain state for one episode, discarded on exit. Used from worker threads."""
        ...
