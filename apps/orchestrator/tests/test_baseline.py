from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from orchestrator.baseline import BaselineAgent, BaselineConfig, EmptyReplyError

TOOLS = [{"type": "function", "function": {"name": "get_order", "parameters": {}}}]
CONVERSATION = [{"role": "user", "content": "Where is order #W1?"}]


def make_agent(complete: Any, max_attempts: int = 3) -> BaselineAgent:
    config = BaselineConfig(
        model="ollama_chat/qwen3.8:27b-q4_K_M",
        llm_args={"temperature": 0.0, "timeout": 300},
        max_attempts=max_attempts,
    )
    return BaselineAgent(config, "Only help with retail orders.", TOOLS, complete)


def test_text_reply_passes_through_with_one_call(fake: Any, reply: Callable[..., Any]) -> None:
    complete = fake(reply("Sure, which order?"))
    turn = make_agent(complete).run_turn(CONVERSATION)

    assert (turn.content, turn.tool_calls, turn.attempts, turn.retries) == (
        "Sure, which order?",
        [],
        1,
        0,
    )
    request = complete.requests[0]
    assert request["model"] == "ollama_chat/qwen3.8:27b-q4_K_M"
    assert request["temperature"] == 0.0 and request["timeout"] == 300
    assert request["tools"] == TOOLS
    assert request["messages"][0]["role"] == "system"
    assert "Only help with retail orders." in request["messages"][0]["content"]
    assert request["messages"][1:] == CONVERSATION


def test_tool_call_reply_is_parsed(fake: Any, reply: Callable[..., Any]) -> None:
    turn = make_agent(fake(reply(None, ("get_order", {"order_id": "#W1"})))).run_turn(CONVERSATION)
    assert turn.content is None
    assert [(c.id, c.name, c.arguments) for c in turn.tool_calls] == [
        ("call_0", "get_order", {"order_id": "#W1"})
    ]


def test_text_alongside_tool_calls_is_dropped(fake: Any, reply: Callable[..., Any]) -> None:
    complete = fake(reply("Let me check.", ("get_order", {"order_id": "#W1"})))
    turn = make_agent(complete).run_turn(CONVERSATION)
    assert turn.content is None
    assert [c.name for c in turn.tool_calls] == ["get_order"]


@pytest.mark.parametrize(
    ("content", "calls", "problem"),
    [
        (None, [], "empty"),
        ("   \n", [], "empty"),
        (None, [("get_order", "{not json")], "aren't JSON"),
        (None, [("get_order", "[1, 2]")], "aren't a JSON object"),
    ],
)
def test_invalid_reply_is_retried_with_a_nudge(
    content: str | None,
    calls: list[tuple[str, str]],
    problem: str,
    fake: Any,
    reply: Callable[..., Any],
) -> None:
    complete = fake(reply(content, *calls), reply("Which order?"))
    turn = make_agent(complete).run_turn(CONVERSATION)

    assert (turn.content, turn.attempts, turn.retries) == ("Which order?", 2, 1)
    assert len(turn.problems) == 1 and problem in turn.problems[0]
    # usage and cost count every attempt, the rejected one included
    assert (turn.prompt_tokens, turn.completion_tokens, turn.cost) == (200, 20, 0.0)
    # the retry carries a one-off nudge after the conversation; the first call doesn't
    first, retry = complete.requests
    assert len(first["messages"]) == 2
    assert retry["messages"][:2] == first["messages"]
    assert problem in retry["messages"][2]["content"]


def test_gives_up_after_max_attempts(fake: Any, reply: Callable[..., Any]) -> None:
    complete = fake(reply(None), reply(None))
    with pytest.raises(EmptyReplyError, match="after 2 attempts"):
        make_agent(complete, max_attempts=2).run_turn(CONVERSATION)
    assert len(complete.requests) == 2


def test_many_attempts_do_not_hit_the_recursion_limit(fake: Any, reply: Callable[..., Any]) -> None:
    complete = fake(*[reply(None)] * 29, reply("ok"))
    turn = make_agent(complete, max_attempts=30).run_turn(CONVERSATION)
    assert turn.attempts == 30


def test_unknown_hosted_price_is_none_not_zero(fake: Any, reply: Callable[..., Any]) -> None:
    config = BaselineConfig(model="someprovider/unpriced-model")
    agent = BaselineAgent(config, "policy", TOOLS, fake(reply("hi")))
    assert agent.run_turn(CONVERSATION).cost is None
