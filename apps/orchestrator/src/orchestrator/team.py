"""Router + specialists: the same customer conversation, split over narrow agents (ADR 0012).

One graph run produces one reply (text or tool calls), like the baseline:

    START -> who's next? -> identity                no customer identified yet
                         -> load_profile (no LLM)   identified, profile not read yet
                         -> router                  nothing planned: talk, plan or transfer
                         -> account|order|billing   the first step of the plan
             a reply for the customer or a domain tool call   -> END
             `plan` or `hand_back` (internal)                 -> who's next?

Tools run outside the graph (τ² or the platform), so a specialist's work spans many turns.
What must survive between turns is `TeamState`: the plan and the notes. The caller keeps it.

What each agent sees: the whole conversation, only its own tools, only its slice of the policy.
"""

from __future__ import annotations

import operator
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypedDict

import litellm
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, ValidationError

from orchestrator.baseline import (
    BaselineConfig,
    Completion,
    EmptyReplyError,
    ToolCallRequest,
    TurnResult,
    build_graph,
)

TRANSFER = "transfer_to_human_agents"
FIND_CUSTOMER = ("find_user_id_by_email", "find_user_id_by_name_zip")
PROFILE = "get_user_details"

# A looping team must still answer: after this many plans in one turn, the router can only
# talk to the customer or transfer them.
MAX_PLANS_PER_TURN = 3
MAX_STEPS = 5


# ---------------------------------------------------------------------------------------
# Who the agents are
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class AgentSpec:
    client_id: str  # its OAuth client, whose scopes must cover its tools
    job: str
    tools: tuple[str, ...]
    policy: tuple[str, ...]  # headings of the domain policy; "" is the text before the first


_DOMAIN = ("Domain basic", "User", "Product", "Order", "Generic action rules")

IDENTITY = AgentSpec(
    client_id="agent-account",
    job="Find out who the customer is, by email or by name + zip code. Do nothing else yet.",
    tools=(*FIND_CUSTOMER, TRANSFER),
    policy=("",),
)
ROUTER = AgentSpec(
    client_id="agent-orchestrator",
    job="Decide who handles the customer's requests.",
    tools=(TRANSFER,),
    policy=("", "Generic action rules"),
)
SPECIALISTS: dict[str, AgentSpec] = {
    "account": AgentSpec(
        client_id="agent-account",
        job="Questions about the customer's profile and list of orders; "
        "changing their default address.",
        tools=(PROFILE, "modify_user_address", "get_order_details"),
        policy=("", *_DOMAIN),
    ),
    "order": AgentSpec(
        client_id="agent-order",
        job="Questions about orders and products; changing a pending order's shipping address "
        "or items; exchanging delivered items.",
        tools=(
            "get_order_details",
            "get_product_details",
            "get_item_details",
            "list_all_product_types",
            "modify_pending_order_address",
            "modify_pending_order_items",
            "exchange_delivered_order_items",
            "calculate",
        ),
        policy=(
            "",
            *_DOMAIN,
            "Modify pending order",
            "Modify items",
            "Exchange delivered order",
        ),
    ),
    "billing": AgentSpec(
        client_id="agent-billing",
        job="Cancelling a pending order; returning delivered items; changing a pending "
        "order's payment method. Everything that ends in a refund.",
        tools=(
            "get_order_details",
            "cancel_pending_order",
            "return_delivered_order_items",
            "modify_pending_order_payment",
            "calculate",
        ),
        policy=(
            "",
            *_DOMAIN,
            "Cancel pending order",
            "Modify pending order",
            "Modify payment",
            "Return delivered order",
        ),
    ),
}


# ---------------------------------------------------------------------------------------
# Internal tools: the graph handles these, they never leave it
# ---------------------------------------------------------------------------------------


class Step(BaseModel):
    specialist: Literal["account", "order", "billing"]
    request: str = Field(min_length=1, description="what the customer wants, with the ids known")


class Plan(BaseModel):
    """Hand the customer's requests to specialists, in this order. One step per request."""

    steps: list[Step] = Field(min_length=1, max_length=MAX_STEPS)


class HandBack(BaseModel):
    """Give the conversation back: your assignment is done, or it isn't yours to handle."""

    outcome: Literal["done", "not_mine"]
    summary: str = Field(description="what was done, or what the customer needs instead")


def _function(name: str, model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    description = schema.pop("description")
    return {
        "type": "function",
        "function": {"name": name, "description": description, "parameters": schema},
    }


INTERNAL: dict[str, type[BaseModel]] = {"plan": Plan, "hand_back": HandBack}


# ---------------------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------------------

_COMMON = """\
You are part of a customer service team that helps one customer, following the <policy>.
To the customer the team is one agent: never mention colleagues or hand-offs.
In each turn either send a message to the customer or make a tool call, never both.
Only use the tools you have. Earlier tool calls in the conversation may be a colleague's."""

ROUTER_INSTRUCTION = """\
Your job: {job}
{team}
- Call `plan` with one step per request, for requests a specialist can handle. Steps on the same
  order: put item changes last, because the order can't be changed or cancelled after them.
- Specialists check the details and ask for confirmation. Don't do that yourself.
- Send a message when you must ask what the customer wants, deny a request, or close.
- To hand over to a human, call `transfer_to_human_agents`."""

SPECIALIST_INSTRUCTION = """\
Your job: {job}
Handle your <assignment>, talking to the customer directly.
Call `hand_back` with "done" once it is finished and the customer raised something else, and with
"not_mine" when they need something outside your job, or a human. Don't refuse such a request
yourself: a colleague may handle it."""


def policy_sections(policy: str) -> dict[str, str]:
    """heading -> that heading's own text, up to the next heading of any level."""
    parts = re.split(r"^(#{2,} .+)$", policy, flags=re.MULTILINE)
    sections = {"": parts[0].strip()}
    for heading, body in zip(parts[1::2], parts[2::2], strict=True):
        sections[heading.lstrip("# ").strip()] = f"{heading}\n{body.rstrip()}"
    return sections


def policy_slice(policy: str, headings: Iterable[str]) -> str:
    """Raises KeyError on a missing heading: a renamed rule must not silently disappear."""
    sections = policy_sections(policy)
    return "\n\n".join(sections[h] for h in headings)


# ---------------------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------------------


class TeamState(BaseModel):
    """What the team remembers between turns, beyond the conversation. Plain JSON."""

    plan: list[Step] = Field(default_factory=list)  # the first step is the active one
    notes: list[str] = Field(default_factory=list)  # one per hand-back


class _Turn(TypedDict):
    conversation: list[dict[str, Any]]
    plan: list[Step]
    notes: Annotated[list[str], operator.add]
    plans_made: Annotated[int, operator.add]
    replies: Annotated[list[TurnResult], operator.add]  # every agent's, internal ones included
    finished: bool  # the last reply leaves the graph


def identified_customer(conversation: list[dict[str, Any]]) -> str | None:
    """The user id the first successful lookup returned. Never something a person typed."""
    lookups = {
        call["id"]
        for message in conversation
        for call in message.get("tool_calls") or []
        if call["function"]["name"] in FIND_CUSTOMER
    }
    for message in conversation:
        if message["role"] != "tool" or message["tool_call_id"] not in lookups:
            continue
        # Ids look like yusuf_rossi_9620. Anything else is an error text.
        if re.fullmatch(r"\S+_\d+", message["content"] or ""):
            return str(message["content"])
    return None


def _called(conversation: list[dict[str, Any]], tool: str) -> bool:
    return any(
        call["function"]["name"] == tool
        for message in conversation
        for call in message.get("tool_calls") or []
    )


# ---------------------------------------------------------------------------------------
# The agents and the graph
# ---------------------------------------------------------------------------------------


class _Agent:
    """One narrow agent: a prompt, its tools, and the baseline's reply graph as a subgraph."""

    def __init__(
        self,
        name: str,
        prompt: str,
        tools: list[dict[str, Any]],
        config: BaselineConfig,
        complete: Completion,
    ) -> None:
        self.name = name
        self.prompt = prompt
        self._names = {tool["function"]["name"] for tool in tools}
        self._limit = config.max_attempts + 1
        self._graph = build_graph(config, tools, complete, self._check)

    def _check(self, calls: list[ToolCallRequest]) -> str | None:
        for call in calls:
            if call.name not in self._names:
                return f"you have no tool {call.name!r}"
            if call.name in INTERNAL:
                if len(calls) > 1:
                    return f"{call.name!r} must be the only tool call"
                try:
                    INTERNAL[call.name].model_validate(call.arguments)
                except ValidationError as error:
                    first = error.errors(include_url=False)[0]
                    return f"{call.name!r} arguments: {first['loc']}: {first['msg']}"
        return None

    def reply(self, conversation: list[dict[str, Any]], context: str = "") -> TurnResult:
        start = time.perf_counter()
        # The context goes last, so the longer, fixed part of the prompt stays cacheable.
        system = f"{self.prompt}\n{context}".rstrip()
        final = self._graph.invoke(
            {
                "messages": [{"role": "system", "content": system}, *conversation],
                "valid": False,
                "attempts": 0,
                "problems": [],
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "cost": 0.0,
            },
            {"recursion_limit": self._limit},
        )
        if not final["valid"]:
            raise EmptyReplyError(f"{self.name}: no valid reply: {final['problems']}")
        return TurnResult(
            content=final["content"],
            tool_calls=final["tool_calls"],
            attempts=final["attempts"],
            prompt_tokens=final["prompt_tokens"],
            completion_tokens=final["completion_tokens"],
            cost=final["cost"],
            seconds=time.perf_counter() - start,
            problems=final["problems"],
            agent=self.name,
        )


def _context(step: Step | None, notes: list[str]) -> str:
    parts = [f"<assignment>\n{step.request}\n</assignment>"] if step else []
    if notes:
        parts.append("<team_notes>\n" + "\n".join(f"- {n}" for n in notes) + "\n</team_notes>")
    return "\n".join(parts)


class TeamAgent:
    """Produces the next reply for a conversation. Holds no conversation state itself."""

    def __init__(
        self,
        config: BaselineConfig,
        policy: str,
        tools: list[dict[str, Any]],
        complete: Completion | None = None,
    ) -> None:
        schemas = {tool["function"]["name"]: tool for tool in tools}
        plan, hand_back = _function("plan", Plan), _function("hand_back", HandBack)
        team = "\n".join(f"- {name}: {spec.job}" for name, spec in SPECIALISTS.items())

        def agent(name: str, spec: AgentSpec, job: str, *internal: dict[str, Any]) -> _Agent:
            prompt = (
                f"<instructions>\n{_COMMON}\n{job.format(job=spec.job, team=team)}\n"
                f"</instructions>\n<policy>\n{policy_slice(policy, spec.policy)}\n</policy>"
            )
            own = [schemas[tool] for tool in spec.tools]
            return _Agent(name, prompt, [*own, *internal], config, complete or litellm.completion)

        self._identity = agent("identity", IDENTITY, "Your job: {job}")
        self._router = agent("router", ROUTER, ROUTER_INSTRUCTION, plan)
        self._router_no_plan = agent("router", ROUTER, ROUTER_INSTRUCTION)
        self._specialists = {
            name: agent(name, spec, SPECIALIST_INSTRUCTION, hand_back)
            for name, spec in SPECIALISTS.items()
        }
        self._graph = self._build()

    def _build(self) -> Any:
        graph = StateGraph(_Turn)
        nodes = {
            "identity": self._run_identity,
            "load_profile": self._load_profile,
            "router": self._run_router,
            **{name: self._specialist_node(name) for name in SPECIALISTS},
        }
        for name, node in nodes.items():
            graph.add_node(name, node)  # type: ignore[call-overload]
        for source in (START, *nodes):
            graph.add_conditional_edges(source, self._next, [*nodes, END])
        return graph.compile()

    @staticmethod
    def _next(state: _Turn) -> str:
        if state["finished"]:
            return END
        if identified_customer(state["conversation"]) is None:
            return "identity"
        if not _called(state["conversation"], PROFILE):
            return "load_profile"
        return state["plan"][0].specialist if state["plan"] else "router"

    def _run_identity(self, state: _Turn) -> dict[str, Any]:
        return {"replies": [self._identity.reply(state["conversation"])], "finished": True}

    @staticmethod
    def _load_profile(state: _Turn) -> dict[str, Any]:
        """Every agent needs the orders and payment methods, so code asks for them, not a model."""
        customer = identified_customer(state["conversation"])
        call = ToolCallRequest(id="load_profile", name=PROFILE, arguments={"user_id": customer})
        reply = TurnResult(None, [call], 0, 0, 0, 0.0, 0.0, [], agent="account")
        return {"replies": [reply], "finished": True}

    def _run_router(self, state: _Turn) -> dict[str, Any]:
        may_plan = state["plans_made"] < MAX_PLANS_PER_TURN
        router = self._router if may_plan else self._router_no_plan
        reply = router.reply(state["conversation"], _context(None, state["notes"]))
        if reply.tool_calls and reply.tool_calls[0].name == "plan":
            steps = Plan.model_validate(reply.tool_calls[0].arguments).steps
            return {"replies": [reply], "plan": steps, "plans_made": 1}
        return {"replies": [reply], "finished": True}

    def _specialist_node(self, name: str) -> Any:
        def node(state: _Turn) -> dict[str, Any]:
            step, *rest = state["plan"]
            reply = self._specialists[name].reply(
                state["conversation"], _context(step, state["notes"])
            )
            if reply.tool_calls and reply.tool_calls[0].name == "hand_back":
                back = HandBack.model_validate(reply.tool_calls[0].arguments)
                return {
                    "replies": [reply],
                    "notes": [f"{name}, {back.outcome}: {back.summary}"],
                    # "not_mine" means the plan was wrong: the router makes a new one
                    "plan": rest if back.outcome == "done" else [],
                }
            return {"replies": [reply], "finished": True}

        return node

    def run_turn(
        self, conversation: list[dict[str, Any]], state: TeamState
    ) -> tuple[TurnResult, TeamState]:
        """Next reply to `conversation` (OpenAI-format dicts, without a system prompt)."""
        start = time.perf_counter()
        final: _Turn = self._graph.invoke(
            {
                "conversation": conversation,
                "plan": state.plan,
                "notes": state.notes,
                "plans_made": 0,
                "replies": [],
                "finished": False,
            },
            # At most: the steps already planned, then per plan its router call and steps, then
            # the router's last word. MAX_PLANS_PER_TURN makes that finite.
            {"recursion_limit": (MAX_PLANS_PER_TURN + 1) * (MAX_STEPS + 1) + 2},
        )
        replies, last = final["replies"], final["replies"][-1]
        costs = [r.cost for r in replies if r.cost is not None]
        result = TurnResult(
            content=last.content,
            tool_calls=last.tool_calls,
            attempts=sum(r.attempts for r in replies),
            prompt_tokens=sum(r.prompt_tokens for r in replies),
            completion_tokens=sum(r.completion_tokens for r in replies),
            cost=sum(costs) if len(costs) == len(replies) else None,
            seconds=time.perf_counter() - start,
            problems=[p for r in replies for p in r.problems],
            agent=last.agent,
        )
        return result, TeamState(plan=final["plan"], notes=final["notes"])
