"""τ²-bench as a `TaskSource` (ADR 0002): benchmark mode, or platform mode (ADR 0011).

Benchmark mode: τ² runs the tools itself. Platform mode: a `ToolPlatform` runs them, and every
answer is checked against τ²'s own. τ² plays the user and scores the same way in both.

Drives τ² through its Python API (`build_text_orchestrator` + `run_simulation`), not the
`tau2 run` CLI, because the CLI can't keep the NL-assertion judge local and would own
concurrency and result files that the runner owns.

The agent is chosen by its registered τ² name; whoever wires the run registers it first
(e.g. `orchestrator.tau2_agent.register()`). This module never imports the agent.

`TAU2_DATA_DIR` must be set before τ² is first imported: installed from git, τ² can't
find its task data otherwise (docs/components/orchestrator.md).
"""

from __future__ import annotations

from contextlib import nullcontext
from typing import Any
from uuid import UUID, uuid4

import tau2.evaluator.evaluator_nl_assertions as nl_eval
from opsdesk_contracts.evals import Episode, EpisodeStatus, ToolCallRecord, Turn
from opsdesk_contracts.tools import ToolPlatform, ToolSession
from pydantic import BaseModel, Field
from tau2 import TextRunConfig
from tau2.data_model.message import AssistantMessage, Message, ToolCall, ToolMessage
from tau2.data_model.semantic_communication import CommunicateScoring
from tau2.data_model.simulation import SimulationRun, TerminationReason
from tau2.environment.environment import Environment
from tau2.evaluator.evaluator import EvaluationType
from tau2.runner import build_text_orchestrator, run_simulation
from tau2.runner.helpers import get_tasks

# Endings that say nothing about the agent: recorded as ERROR, kept out of pass^k.
# Everything else (user stop, max steps, the agent breaking protocol...) gets scored.
ABORTED = frozenset(
    {
        TerminationReason.TIMEOUT,
        TerminationReason.USER_ERROR,  # the simulated user broke, not the agent
        TerminationReason.INFRASTRUCTURE_ERROR,
        TerminationReason.UNEXPECTED_ERROR,
    }
)

ROLES = {"user": "user", "assistant": "agent", "tool": "tool"}


class Tau2Settings(BaseModel):
    domain: str = "retail"
    agent: str = Field(description="registered τ² agent name, e.g. opsdesk_baseline")
    agent_model: str
    user_model: str
    judge_model: str = Field(description="NL-assertion and COMMUNICATE judge")
    llm_args: dict[str, Any] = Field(
        default_factory=lambda: {"temperature": 0.0}, description="for every role"
    )
    call_timeout_s: float = Field(default=300, description="per model call (τ²: none)")
    episode_timeout_s: float = Field(default=1800, description="wall clock (τ²: none)")
    max_steps: int = 100

    @property
    def role_args(self) -> dict[str, Any]:
        return {**self.llm_args, "timeout": self.call_timeout_s}


def configure_nl_judge(model: str, args: dict[str, Any]) -> None:
    """Point τ²'s NL-assertion judge at `model` (ADR 0002).

    The judge has no CLI flag or parameter: `evaluator_nl_assertions` reads two module
    globals at call time. Setting them on `tau2.config` instead would do nothing, because
    that module copied the values at import. Process-wide: one judge per process.
    """
    nl_eval.DEFAULT_LLM_NL_ASSERTIONS = model
    nl_eval.DEFAULT_LLM_NL_ASSERTIONS_ARGS = dict(args)


class ToolParityError(RuntimeError):
    """The platform answered a tool call differently from τ²: the episode can't be scored."""


def route_tools(environment: Environment, session: ToolSession) -> None:
    """Send this environment's agent tool calls to the platform, checking each answer.

    τ²'s environment runs every call too, as the reference. That catches any difference at the
    call that caused it, reads included; τ²'s own replay compares writes only. Tools the
    platform doesn't serve (`calculate`, `transfer_to_human_agents`, names the model made up)
    stay with τ².
    """
    local = environment.get_response

    def get_response(call: ToolCall) -> ToolMessage:
        if call.requestor != "assistant" or call.name not in session.tool_names:
            return local(call)
        got = session.call(call.name, call.arguments)
        if got.rejected:
            # The platform checks arguments against the tool's schema; τ² doesn't, and words
            # its errors differently. Nothing ran, and "rejected" tells replay to skip it.
            return ToolMessage(
                id=call.id,
                role="tool",
                requestor=call.requestor,
                content=got.text,
                error=True,
                execution_status="rejected",
            )
        expected = local(call)
        if (got.text, got.is_error) != (expected.content, bool(expected.error)):
            raise ToolParityError(
                f"{call.name}({call.arguments}): platform {got.text!r}, τ² {expected.content!r}"
            )
        return expected

    environment.get_response = get_response


class Tau2TaskSource:
    """Built once per run; `run_episode` is then called from worker threads, once per job."""

    def __init__(self, settings: Tau2Settings, platform: ToolPlatform | None = None) -> None:
        self.settings = settings
        self._platform = platform  # None: benchmark mode
        # Same args for every role: temperature etc. plus the per-call timeout, so no
        # model call (agent, user simulator, judge) can hang an episode forever.
        args = settings.role_args
        # τ² has three LLM roles besides our agent's: the user simulator, the COMMUNICATE
        # judge and the NL-assertion judge. The first two are configured through
        # TextRunConfig below; the third only through this module-global override.
        configure_nl_judge(settings.judge_model, args)
        self._scoring = CommunicateScoring(
            scorer="semantic", judge={"model": settings.judge_model, "model_args": args}
        )
        self._config = TextRunConfig(
            domain=settings.domain,
            agent=settings.agent,
            llm_agent=settings.agent_model,
            llm_args_agent=args,
            user="user_simulator",
            llm_user=settings.user_model,
            llm_args_user=args,
            communicate_scoring=self._scoring,
            max_steps=settings.max_steps,
            timeout=settings.episode_timeout_s,
        )

    def run_episode(self, run_id: UUID, task_id: str, trial: int, seed: int) -> Episode:
        # 1. Load the task: the customer's hidden scenario, the starting database and the
        #    expected outcome (reference actions, NL assertions).
        task = get_tasks(self.settings.domain, task_ids=[task_id])[0]
        # 2. Build the episode: τ² looks up our agent's factory by name (registered by the
        #    app), builds the user simulator and a fresh environment (the retail DB + tools).
        #    The seed fixes the user simulator's randomness for this trial.
        orchestrator = build_text_orchestrator(self._config, task, seed=seed)
        # 3. Play it to the end and score it. This call blocks for the whole episode
        #    (minutes on a local model); that's why the runner calls us in a worker thread.
        #    Any exception (our agent's EmptyReplyError, a model timeout) propagates up,
        #    and the runner turns it into an ERROR episode.
        #    In platform mode the tools run in a platform episode of their own.
        tools = self._platform.episode(f"eval-{uuid4().hex}") if self._platform else nullcontext()
        with tools as session:
            if session is not None:
                route_tools(orchestrator.environment, session)
            sim = run_simulation(
                orchestrator, evaluation_type=EvaluationType.ALL, communicate_scoring=self._scoring
            )
        # 4. Translate τ²'s result into our benchmark-neutral Episode.
        return to_episode(sim, run_id, trial, seed)


def to_episode(sim: SimulationRun, run_id: UUID, trial: int, seed: int) -> Episode:
    """Map a finished τ² simulation to our `Episode`."""
    messages: list[Message] = list(sim.messages or [])
    # τ²'s reward is the product of the task's checks (DB match x NL assertions ...):
    # 1.0 only if every check passed, so "solved" means reward == 1.
    reward = sim.reward_info.reward if sim.reward_info is not None else None
    # Decide the outcome. Order matters: an aborted episode is an ERROR even if τ² still
    # computed a (meaningless) reward for the half-finished conversation.
    if sim.termination_reason in ABORTED:
        status, error = EpisodeStatus.ERROR, f"episode ended: {sim.termination_reason.value}"
    elif reward is None:
        status, error = EpisodeStatus.ERROR, "τ² returned no reward"
    else:
        status, error = (EpisodeStatus.SUCCESS if reward >= 1.0 else EpisodeStatus.FAILURE), None

    agent = [m for m in messages if isinstance(m, AssistantMessage)]
    # τ² opens every text episode with a canned greeting that no model produced: no usage
    # and no cost. Model replies always carry usage, so "usage is None" marks the greeting.
    replies = [m for m in agent if m.usage is not None]
    return Episode(
        run_id=run_id,
        task_id=sim.task_id,
        trial=trial,
        seed=seed,
        status=status,
        reward=reward,
        termination_reason=sim.termination_reason.value,
        error=error,
        cost_usd=_episode_cost(messages, replies),
        tokens_in=sum((m.usage or {}).get("prompt_tokens", 0) for m in replies),
        tokens_out=sum((m.usage or {}).get("completion_tokens", 0) for m in replies),
        # written by our agent wrapper (orchestrator.tau2_agent); 0 for other agents
        reply_retries=sum((m.raw_data or {}).get("reply_retries", 0) for m in replies),
        # The full conversation, one row per message, and every tool call pulled out of
        # it, so SQL can answer "which tools fail most?" without parsing JSON.
        turns=[_turn(i, m) for i, m in enumerate(messages)],
        tool_calls=_tool_calls(messages),
    )


def _episode_cost(messages: list[Message], replies: list[AssistantMessage]) -> float | None:
    """Agent + user cost. None if any agent reply's price was unknown.

    τ²'s own `agent_cost` is always None for text runs (the greeting has no cost), so it's
    recomputed here. τ² prices user-simulator calls itself and logs 0.0 when it can't.
    """
    if any(m.cost is None for m in replies):
        return None
    users = [m for m in messages if m.role == "user"]
    return sum(m.cost or 0.0 for m in [*replies, *users])


def _turn(idx: int, message: Message) -> Turn:
    usage = getattr(message, "usage", None) or {}
    return Turn(
        turn_idx=idx,
        role=ROLES[message.role],  # type: ignore[arg-type]
        # written by our agent wrapper, like reply_retries; None for anyone else
        agent_name=(getattr(message, "raw_data", None) or {}).get("agent"),
        content=message.model_dump(mode="json", exclude_none=True),
        tokens_in=usage.get("prompt_tokens"),
        tokens_out=usage.get("completion_tokens"),
    )


def _tool_calls(messages: list[Message]) -> list[ToolCallRecord]:
    """Each agent tool call, with ok/error from the tool result that answers it.

    Results follow their call directly, matched by id; ids are only unique within a turn.
    """
    records: list[ToolCallRecord] = []
    for idx, message in enumerate(messages):
        if not isinstance(message, AssistantMessage) or not message.tool_calls:
            continue
        results: dict[str, ToolMessage] = {}
        for later in messages[idx + 1 :]:
            if not isinstance(later, ToolMessage):
                break
            results[later.id] = later
        for call in message.tool_calls:
            result = results.get(call.id)
            records.append(
                ToolCallRecord(
                    turn_idx=idx,
                    tool_name=call.name,
                    args=call.arguments,
                    status="error" if result is not None and result.error else "ok",
                )
            )
    return records
