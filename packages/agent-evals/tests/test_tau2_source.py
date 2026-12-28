from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any
from uuid import uuid4

import pytest
import tau2.evaluator.evaluator_nl_assertions as nl_eval
from agent_evals.adapters.tau2_source import (
    ToolParityError,
    _turn,
    configure_nl_judge,
    route_tools,
    to_episode,
)
from opsdesk_contracts.evals import EpisodeStatus
from opsdesk_contracts.tools import ToolReply
from tau2.data_model.message import AssistantMessage, ToolCall, ToolMessage, UserMessage
from tau2.data_model.simulation import RewardInfo, SimulationRun, TerminationReason

RUN = uuid4()


def test_judge_override_reaches_the_nl_assertion_evaluator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # register the originals so monkeypatch restores them after the test
    monkeypatch.setattr(nl_eval, "DEFAULT_LLM_NL_ASSERTIONS", nl_eval.DEFAULT_LLM_NL_ASSERTIONS)
    monkeypatch.setattr(
        nl_eval, "DEFAULT_LLM_NL_ASSERTIONS_ARGS", nl_eval.DEFAULT_LLM_NL_ASSERTIONS_ARGS
    )
    seen: dict[str, Any] = {}

    def fake_generate(model: str, messages: list[Any], **kwargs: Any) -> AssistantMessage:
        seen.update(model=model, **kwargs)
        verdict = {"results": [{"expectedOutcome": "x", "reasoning": "r", "metExpectation": True}]}
        return AssistantMessage(role="assistant", content=json.dumps(verdict))

    monkeypatch.setattr(nl_eval, "generate", fake_generate)

    configure_nl_judge("ollama_chat/qwen3.8:27b-q4_K_M", {"temperature": 0.0, "timeout": 300})
    nl_eval.NLAssertionsEvaluator.evaluate_nl_assertions(
        [UserMessage(role="user", content="hi")], ["x"]
    )

    # If a τ² upgrade renamed the constant, this would show the paid default model.
    assert seen["model"] == "ollama_chat/qwen3.8:27b-q4_K_M"
    assert seen["timeout"] == 300 and "reasoning_effort" not in seen


def agent(
    content: str | None = None,
    calls: list[ToolCall] | None = None,
    cost: float | None = 0.0,
    retries: int = 0,
) -> AssistantMessage:
    return AssistantMessage(
        role="assistant",
        content=content,
        tool_calls=calls,
        cost=cost,
        usage={"prompt_tokens": 100, "completion_tokens": 10},
        raw_data={"reply_attempts": retries + 1, "reply_retries": retries, "rejected": []},
    )


def simulation(
    reward: float | None = 1.0,
    reason: TerminationReason = TerminationReason.USER_STOP,
    last_agent_cost: float | None = 0.0,
) -> SimulationRun:
    messages = [
        AssistantMessage(role="assistant", content="Hi! How can I help you today?"),  # greeting
        UserMessage(role="user", content="Exchange my order", cost=0.0),
        agent(
            calls=[
                ToolCall(id="c1", name="get_order_details", arguments={"order_id": "#W1"}),
                ToolCall(id="c2", name="get_product_details", arguments={"id": "9"}),
            ]
        ),
        ToolMessage(id="c1", role="tool", content="{}"),
        ToolMessage(id="c2", role="tool", content="Error: not found", error=True),
        agent(content="Done.", cost=last_agent_cost, retries=2),
        UserMessage(role="user", content="###STOP###", cost=0.0),
    ]
    return SimulationRun(
        id="sim",
        task_id="7",
        start_time="t0",
        end_time="t1",
        duration=3.0,
        termination_reason=reason,
        messages=messages,
        reward_info=None if reward is None else RewardInfo(reward=reward),
    )


def test_solved_episode_maps_turns_tool_calls_tokens_and_retries() -> None:
    episode = to_episode(simulation(), RUN, trial=1, seed=42)

    assert (episode.task_id, episode.trial, episode.seed) == ("7", 1, 42)
    assert episode.status is EpisodeStatus.SUCCESS and episode.reward == 1.0
    assert episode.error is None and episode.termination_reason == "user_stop"
    # the greeting has no usage: only the two model replies count
    assert (episode.tokens_in, episode.tokens_out) == (200, 20)
    assert episode.reply_retries == 2
    assert episode.cost_usd == 0.0  # not None, even though the greeting has no cost
    assert [t.role for t in episode.turns] == [
        "agent",
        "user",
        "agent",
        "tool",
        "tool",
        "agent",
        "user",
    ]
    assert episode.turns[2].tokens_in == 100 and episode.turns[0].tokens_in is None
    assert [(c.turn_idx, c.tool_name, c.status) for c in episode.tool_calls] == [
        (2, "get_order_details", "ok"),
        (2, "get_product_details", "error"),
    ]
    assert episode.tool_calls[0].args == {"order_id": "#W1"}


def test_unsolved_episode_is_a_failure() -> None:
    episode = to_episode(simulation(reward=0.0), RUN, trial=0, seed=1)
    assert episode.status is EpisodeStatus.FAILURE and episode.error is None


@pytest.mark.parametrize(
    "reason", [TerminationReason.TIMEOUT, TerminationReason.INFRASTRUCTURE_ERROR]
)
def test_aborted_episode_is_an_error_not_a_failure(reason: TerminationReason) -> None:
    episode = to_episode(simulation(reward=0.0, reason=reason), RUN, trial=0, seed=1)
    assert episode.status is EpisodeStatus.ERROR
    assert episode.error == f"episode ended: {reason.value}"


def test_agent_protocol_errors_are_scored_not_excused() -> None:
    episode = to_episode(
        simulation(reward=0.0, reason=TerminationReason.AGENT_ERROR), RUN, trial=0, seed=1
    )
    assert episode.status is EpisodeStatus.FAILURE


def test_missing_reward_is_an_error() -> None:
    episode = to_episode(simulation(reward=None), RUN, trial=0, seed=1)
    assert episode.status is EpisodeStatus.ERROR


def test_unknown_agent_price_makes_episode_cost_unknown() -> None:
    episode = to_episode(simulation(last_agent_cost=None), RUN, trial=0, seed=1)
    assert episode.cost_usd is None


# --- platform mode ---


class LocalTools:
    """Just the part of τ²'s environment that `route_tools` touches."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def get_response(self, call: ToolCall) -> ToolMessage:
        self.calls.append(call.name)
        return ToolMessage(id=call.id, role="tool", content="42", requestor=call.requestor)


class FakeSession:
    tool_names = frozenset({"get_order_details"})

    def __init__(self, reply: ToolReply) -> None:
        self.reply = reply
        self.calls: list[str] = []

    def call(self, name: str, arguments: Mapping[str, Any]) -> ToolReply:
        self.calls.append(name)
        return self.reply


def routed(reply: ToolReply) -> tuple[Any, FakeSession, list[str]]:
    env: Any = LocalTools()
    session = FakeSession(reply)
    route_tools(env, session)
    return env, session, env.calls


ORDER = ToolCall(id="c1", name="get_order_details", arguments={"order_id": "#W1"})


def test_served_tools_run_on_the_platform_and_the_rest_in_tau2() -> None:
    env, session, _ = routed(ToolReply(text="42"))
    assert env.get_response(ORDER).content == "42"
    env.get_response(ToolCall(id="c2", name="calculate", arguments={}))
    env.get_response(ORDER.model_copy(update={"requestor": "user"}))
    assert session.calls == ["get_order_details"]


@pytest.mark.parametrize("reply", [ToolReply(text="43"), ToolReply(text="42", is_error=True)])
def test_an_answer_that_differs_from_tau2s_stops_the_episode(reply: ToolReply) -> None:
    env, _, _ = routed(reply)
    with pytest.raises(ToolParityError, match="get_order_details"):
        env.get_response(ORDER)


def test_a_rejected_call_runs_nowhere_and_is_skipped_by_replay() -> None:
    env, _, local_calls = routed(ToolReply(text="Error: bad", is_error=True, rejected=True))
    message = env.get_response(ORDER)
    assert (message.error, message.execution_status) == (True, "rejected")
    assert local_calls == []


def test_a_turn_records_which_agent_of_a_team_spoke() -> None:
    message = agent(content="hi")
    message.raw_data = {"agent": "billing"}
    assert _turn(1, message).agent_name == "billing"
    assert _turn(0, UserMessage(role="user", content="hi")).agent_name is None
