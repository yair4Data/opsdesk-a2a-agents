from __future__ import annotations

from collections.abc import Callable
from typing import Any

from orchestrator.tau2_agent import AGENT_NAME, Tau2BaselineAgent, create_agent, register
from tau2.data_model.message import MultiToolMessage, ToolMessage, UserMessage
from tau2.environment.tool import as_tool
from tau2.registry import registry


def get_order(order_id: str) -> str:
    """Look up an order.

    Args:
        order_id: The order id, such as '#W0000000'.
    """
    return "{}"


def build(complete: Any) -> Tau2BaselineAgent:
    # the same keyword arguments τ²'s runner passes to an agent factory
    return create_agent(
        tools=[as_tool(get_order)],
        domain_policy="Retail policy.",
        llm="ollama_chat/qwen3.8:27b-q4_K_M",
        llm_args={"temperature": 0.0},
        task=None,
        audio_native_config=None,
        complete=complete,
    )


def test_register_is_idempotent_and_exposes_the_factory(
    fake: Any, reply: Callable[..., Any]
) -> None:
    register()
    register()
    assert registry.get_agent_factory(AGENT_NAME) is create_agent


def test_factory_passes_tau2_tool_schemas_and_model(fake: Any, reply: Callable[..., Any]) -> None:
    complete = fake(reply("Hello"))
    agent = build(complete)
    agent.generate_next_message(UserMessage(role="user", content="hi"), agent.get_init_state())
    request = complete.requests[0]
    assert request["model"] == "ollama_chat/qwen3.8:27b-q4_K_M"
    assert request["tools"][0]["function"]["name"] == "get_order"
    assert "order_id" in request["tools"][0]["function"]["parameters"]["properties"]


def test_episode_turns_build_history_and_record_retries(
    fake: Any, reply: Callable[..., Any]
) -> None:
    complete = fake(
        reply(None, ("get_order", {"order_id": "#W1"})),
        reply(None),  # empty: retried
        reply("It shipped."),
    )
    agent = build(complete)
    state = agent.get_init_state()

    first, state = agent.generate_next_message(
        UserMessage(role="user", content="Where is #W1?"), state
    )
    assert first.content is None and first.tool_calls is not None
    assert first.tool_calls[0].arguments == {"order_id": "#W1"}
    assert first.raw_data == {
        "reply_attempts": 1,
        "reply_retries": 0,
        "rejected": [],
        "agent": "baseline",
    }

    results = MultiToolMessage(
        role="tool",
        tool_messages=[ToolMessage(id="call_0", role="tool", content='{"status": "shipped"}')],
    )
    second, state = agent.generate_next_message(results, state)
    assert second.content == "It shipped." and second.tool_calls is None
    assert second.raw_data is not None and second.raw_data["reply_retries"] == 1
    assert second.cost == 0.0
    assert second.usage == {"prompt_tokens": 200, "completion_tokens": 20}

    # the model saw the tool call and its result, linked by id
    sent = complete.requests[1]["messages"]  # second turn, before its retry
    assert [m["role"] for m in sent] == ["system", "user", "assistant", "tool"]
    assert sent[3]["tool_call_id"] == "call_0"
    assert [m.role for m in state.messages] == ["user", "assistant", "tool", "assistant"]


def test_team_adapter_keeps_the_plan_between_turns_and_names_the_speaker(
    fake: Any, reply: Callable[..., Any]
) -> None:
    from orchestrator.baseline import TurnResult
    from orchestrator.tau2_agent import Tau2TeamAgent
    from orchestrator.team import TeamAgent, TeamState

    class FakeTeam(TeamAgent):
        def __init__(self) -> None:
            self.seen: list[TeamState] = []

        def run_turn(
            self, conversation: list[dict[str, Any]], state: TeamState
        ) -> tuple[TurnResult, TeamState]:
            self.seen.append(state)
            turn = TurnResult("hi", [], 1, 1, 1, 0.0, 0.0, [], agent="billing")
            return turn, TeamState(notes=[*state.notes, "x"])

    team = FakeTeam()
    agent = Tau2TeamAgent([as_tool(get_order)], "policy", team)
    state = agent.get_init_state()
    for text in ("a", "b"):
        message, state = agent.generate_next_message(UserMessage(role="user", content=text), state)
    assert [s.notes for s in team.seen] == [[], ["x"]]
    assert message.raw_data is not None and message.raw_data["agent"] == "billing"
