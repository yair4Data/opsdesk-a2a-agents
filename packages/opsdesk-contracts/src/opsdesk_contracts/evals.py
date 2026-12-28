"""Eval data models and the two ports an eval runner depends on.

An eval *run* plays N tasks x k trials; each play is an *episode*. The runner doesn't know
which benchmark produced an episode (a `TaskSource` does that) or where it's kept (a
`TrajectoryStore` does that). Both are `Protocol`s: any class with these methods fits, no
inheritance needed.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal, Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


def _now() -> datetime:
    return datetime.now(UTC)


class EpisodeStatus(StrEnum):
    SUCCESS = "success"  # the benchmark scored the task as solved
    FAILURE = "failure"  # it ran to the end and the agent didn't solve it
    ERROR = "error"  # it didn't run to the end (timeout, crash): no verdict on the agent


class RunStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"  # every planned episode was played
    STOPPED_ON_BUDGET = "stopped_on_budget"  # the cost cap stopped new episodes starting
    FAILED = "failed"  # the runner itself crashed (e.g. the store was unreachable)


class EvalRun(BaseModel):
    """One run's identity and fixed conditions: what must match for two runs to compare."""

    run_id: UUID = Field(default_factory=uuid4)
    git_sha: str
    config_name: str  # names an ablation row, e.g. "baseline"
    domain: str
    agent_model: str
    user_model: str
    judge_model: str
    model_digests: dict[str, str] = Field(default_factory=dict)  # model -> exact build
    settings: dict[str, Any] = Field(default_factory=dict)  # sampling args, k, task ids...
    cost_cap_usd: float
    status: RunStatus = RunStatus.RUNNING
    started_at: datetime = Field(default_factory=_now)


class Turn(BaseModel):
    """One message of the conversation, in order."""

    turn_idx: int
    role: Literal["user", "agent", "tool"]
    agent_name: str | None = None  # which agent spoke, when a team plays the agent role
    content: dict[str, Any]  # the message as the benchmark recorded it
    tokens_in: int | None = None
    tokens_out: int | None = None


class ToolCallRecord(BaseModel):
    turn_idx: int  # the agent turn that asked for the call
    tool_name: str
    args: dict[str, Any]
    status: Literal["ok", "error", "blocked_by_guardrail"]
    idempotency_key: str | None = None
    latency_ms: int | None = None


class Episode(BaseModel):
    episode_id: UUID = Field(default_factory=uuid4)
    run_id: UUID
    task_id: str
    trial: int
    seed: int
    status: EpisodeStatus
    reward: float | None = None
    termination_reason: str | None = None
    error: str | None = None
    cost_usd: float | None = None  # None: some model call had no known price
    latency_ms: int | None = None
    tokens_in: int = 0  # agent tokens, summed over the episode
    tokens_out: int = 0
    reply_retries: int = 0
    trace_id: str | None = None
    turns: list[Turn] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)


class TaskSource(Protocol):
    """A benchmark: plays one task once and reports how it went.

    Implementations return an `Episode` for any run that reached a verdict or a
    recognised abort; they may raise for anything else, and the runner records the
    exception as an error episode.
    """

    def run_episode(self, run_id: UUID, task_id: str, trial: int, seed: int) -> Episode: ...


class TrajectoryStore(Protocol):
    """Where runs and their episodes are kept."""

    def create_run(self, run: EvalRun) -> None: ...

    def save_episode(self, episode: Episode) -> None: ...

    def finish_run(self, run_id: UUID, status: RunStatus, cost_usd: float | None) -> None: ...
