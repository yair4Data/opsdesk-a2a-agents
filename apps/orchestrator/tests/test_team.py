from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from orchestrator.baseline import BaselineConfig, EmptyReplyError
from orchestrator.team import (
    IDENTITY,
    MAX_PLANS_PER_TURN,
    ROUTER,
    SPECIALISTS,
    Step,
    TeamAgent,
    TeamState,
    identified_customer,
    policy_slice,
)

ROOT = Path(__file__).parents[3]
HEADINGS = [
    "Domain basic",
    "User",
    "Product",
    "Order",
    "Generic action rules",
    "Cancel pending order",
    "Modify pending order",
    "Modify payment",
    "Modify items",
    "Return delivered order",
    "Exchange delivered order",
]
POLICY = "# Policy\nIdentify first.\n\n" + "\n\n".join(f"## {h}\nrule: {h}." for h in HEADINGS)
ALL_SPECS = {"identity": IDENTITY, "router": ROUTER, **SPECIALISTS}
TOOLS = [
    {"type": "function", "function": {"name": name, "parameters": {}}}
    for name in sorted({tool for spec in ALL_SPECS.values() for tool in spec.tools})
]


def call(name: str, args: dict[str, Any], id: str) -> dict[str, Any]:
    function = {"name": name, "arguments": json.dumps(args)}
    return {"role": "assistant", "content": None, "tool_calls": [{"id": id, "function": function}]}


def result(id: str, content: str) -> dict[str, Any]:
    return {"role": "tool", "tool_call_id": id, "content": content}


HELLO = {"role": "user", "content": "Cancel #W1. I'm Yusuf Rossi, 19122."}
LOOKUP = [
    HELLO,
    call("find_user_id_by_name_zip", {}, "a"),
    result("a", "yusuf_rossi_9620"),
]
IDENTIFIED = [*LOOKUP, call("get_user_details", {}, "b"), result("b", "{}")]


def team(complete: Any) -> TeamAgent:
    return TeamAgent(BaselineConfig(model="ollama_chat/x"), POLICY, TOOLS, complete)


def tool_names(request: dict[str, Any]) -> set[str]:
    return {tool["function"]["name"] for tool in request["tools"]}


def plan(*steps: tuple[str, str]) -> tuple[str, Any]:
    return ("plan", {"steps": [{"specialist": s, "request": r} for s, r in steps]})


def test_before_identification_no_agent_can_read_or_change_data(
    fake: Any, reply: Callable[..., Any]
) -> None:
    complete = fake(reply("What is your email?"))
    turn, _ = team(complete).run_turn([HELLO], TeamState())
    assert (turn.agent, turn.content) == ("identity", "What is your email?")
    assert tool_names(complete.requests[0]) == set(IDENTITY.tools)


@pytest.mark.parametrize("text", ["Error: User not found", "Input validation error: zip_1"])
def test_a_failed_lookup_or_a_typed_id_identifies_nobody(text: str) -> None:
    failed = [HELLO, call("find_user_id_by_email", {}, "a"), result("a", text)]
    assert identified_customer(failed) is None
    assert identified_customer([{"role": "user", "content": "yusuf_rossi_9620"}]) is None
    assert identified_customer(LOOKUP) == "yusuf_rossi_9620"


def test_profile_is_loaded_without_a_model_call(fake: Any) -> None:
    complete = fake()
    turn, _ = team(complete).run_turn(LOOKUP, TeamState())
    assert [(c.name, c.arguments) for c in turn.tool_calls] == [
        ("get_user_details", {"user_id": "yusuf_rossi_9620"})
    ]
    assert complete.requests == [] and turn.cost == 0.0


def test_router_plans_and_the_specialist_answers_in_the_same_turn(
    fake: Any, reply: Callable[..., Any]
) -> None:
    complete = fake(
        reply(None, plan(("billing", "cancel #W1"), ("order", "exchange #W2"))),
        reply(None, ("get_order_details", {"order_id": "#W1"})),
    )
    turn, state = team(complete).run_turn(IDENTIFIED, TeamState())

    assert turn.agent == "billing" and turn.tool_calls[0].name == "get_order_details"
    assert [s.specialist for s in state.plan] == ["billing", "order"]
    # both model calls are paid for, and a hand-off isn't a retry
    assert (turn.prompt_tokens, turn.attempts, turn.retries) == (200, 2, 0)

    router, billing = complete.requests
    assert tool_names(router) == {"plan", "transfer_to_human_agents"}
    assert tool_names(billing) == {*SPECIALISTS["billing"].tools, "hand_back"}
    prompt = billing["messages"][0]["content"]
    assert "cancel #W1" in prompt and "rule: Return delivered order." in prompt
    assert "rule: Exchange delivered order." not in prompt


def test_the_active_specialist_keeps_the_conversation_without_the_router(
    fake: Any, reply: Callable[..., Any]
) -> None:
    complete = fake(reply("Shall I cancel it?"))
    before = TeamState(plan=[Step(specialist="billing", request="cancel #W1")])
    turn, after = team(complete).run_turn(IDENTIFIED, before)
    assert turn.agent == "billing" and after == before


def test_done_moves_to_the_next_step_with_a_note(fake: Any, reply: Callable[..., Any]) -> None:
    complete = fake(
        reply(None, ("hand_back", {"outcome": "done", "summary": "#W1 cancelled"})),
        reply("Which size?"),
    )
    steps = [
        Step(specialist="billing", request="cancel #W1"),
        Step(specialist="order", request="exchange #W2"),
    ]
    turn, state = team(complete).run_turn(IDENTIFIED, TeamState(plan=steps))
    assert turn.agent == "order" and state.plan == steps[1:]
    assert "#W1 cancelled" in complete.requests[1]["messages"][0]["content"]


def test_not_mine_drops_the_plan_and_asks_the_router_again(
    fake: Any, reply: Callable[..., Any]
) -> None:
    complete = fake(
        reply(None, ("hand_back", {"outcome": "not_mine", "summary": "wants a human"})),
        reply(None, ("transfer_to_human_agents", {"summary": "x"})),
    )
    steps = [Step(specialist="billing", request="a"), Step(specialist="order", request="b")]
    turn, state = team(complete).run_turn(IDENTIFIED, TeamState(plan=steps))
    assert turn.agent == "router" and turn.tool_calls[0].name == "transfer_to_human_agents"
    assert state.plan == []


def test_a_hand_off_loop_ends_with_a_reply(fake: Any, reply: Callable[..., Any]) -> None:
    bounce = [
        reply(None, plan(("order", "x"))),
        reply(None, ("hand_back", {"outcome": "not_mine", "summary": "no"})),
    ]
    complete = fake(*bounce * MAX_PLANS_PER_TURN, reply("I can't help with that."))
    turn, _ = team(complete).run_turn(IDENTIFIED, TeamState())
    assert turn.content == "I can't help with that."
    assert "plan" not in tool_names(complete.requests[-1])


def test_the_longest_possible_turn_fits_the_recursion_limit(
    fake: Any, reply: Callable[..., Any]
) -> None:
    done = reply(None, ("hand_back", {"outcome": "done", "summary": "ok"}))
    five = [("order", "x")] * 5
    script = [done] * 5 + [reply(None, plan(*five)), *[done] * 5] * MAX_PLANS_PER_TURN
    steps = [Step(specialist="order", request="x")] * 5
    turn, _ = team(fake(*script, reply("Bye"))).run_turn(IDENTIFIED, TeamState(plan=steps))
    assert turn.content == "Bye"


@pytest.mark.parametrize(
    ("calls", "problem"),
    [
        ([("exchange_delivered_order_items", {})], "no tool 'exchange_delivered_order_items'"),
        ([("hand_back", {"outcome": "maybe", "summary": ""})], "'hand_back' arguments"),
        (
            [
                ("get_order_details", {"order_id": "#W1"}),
                ("hand_back", {"outcome": "done", "summary": ""}),
            ],
            "only tool call",
        ),
    ],
)
def test_calls_outside_the_agents_job_are_rejected_and_retried(
    calls: list[tuple[str, Any]], problem: str, fake: Any, reply: Callable[..., Any]
) -> None:
    state = TeamState(plan=[Step(specialist="billing", request="cancel #W1")])
    turn, _ = team(fake(reply(None, *calls), reply("ok"))).run_turn(IDENTIFIED, state)
    assert turn.retries == 1 and problem in turn.problems[0]

    with pytest.raises(EmptyReplyError, match="billing"):
        team(fake(*[reply(None, *calls)] * 3)).run_turn(IDENTIFIED, state)


def test_a_renamed_policy_heading_fails_loudly() -> None:
    with pytest.raises(KeyError, match="Modify items"):
        policy_slice(POLICY.replace("## Modify items", "## Change items"), ["Modify items"])


def test_every_policy_rule_reaches_some_specialist() -> None:
    assert {h for spec in SPECIALISTS.values() for h in spec.policy} == {"", *HEADINGS}


def test_each_agents_oauth_scopes_cover_its_tools_and_no_tool_is_orphaned() -> None:
    served = {
        tool["name"]: tool["scope"]
        for app in ("mcp_orders", "mcp_billing")
        for tool in json.loads((ROOT / f"apps/{app}/src/{app}/tools.json").read_text())
    }
    realm = json.loads((ROOT / "deploy/keycloak/opsdesk-realm.json").read_text())
    scopes = {c["clientId"]: set(c.get("defaultClientScopes", [])) for c in realm["clients"]}
    for name, spec in ALL_SPECS.items():
        needed = {served[tool] for tool in spec.tools if tool in served}
        assert needed <= scopes[spec.client_id], name
    assert served.keys() <= {tool for spec in ALL_SPECS.values() for tool in spec.tools}
