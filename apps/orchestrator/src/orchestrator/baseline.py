"""Single-agent baseline: one LangGraph graph, every tool, the policy in the system prompt.

The graph produces exactly one valid assistant reply per turn. It doesn't run tools: in
benchmark mode τ²-bench runs them and sends the results back as the next turn (ADR 0002).

    START -> call_model --(valid reply)--------------------------> END
                 ^   |
                 |   +--(empty/malformed, attempts left)--+
                 +----------------------------------------+
                     +--(empty/malformed, none left)------> END, run_turn raises

Messages are OpenAI-format dicts, the format LiteLLM takes, so the agent calls models
exactly as τ²'s user simulator and judge do (ADR 0003).

HOW TO READ THIS FILE (top to bottom is also the order things happen in):

1. `BaselineAgent.__init__` (bottom of the file) runs once per episode. It renders the system
   prompt and compiles the graph with `build_graph`.
2. `BaselineAgent.run_turn` runs once per turn. It builds the graph's starting state
   (system prompt + the conversation so far) and calls `graph.invoke(...)`.
3. Inside the graph, `call_model` sends the request to the model, and `parse_reply` decides
   whether the answer can be sent. `route` then either ends the graph or loops back to
   `call_model` for another attempt.
4. `run_turn` reads the final state and returns a `TurnResult`, or raises if no attempt
   produced a valid reply.

There are two loops in an agent, and only one of them lives here:
- the AGENT loop (model -> run tools -> model -> ...) is driven by τ²: each pass is one
  `run_turn` call, and the tool results come back in `conversation` on the next call;
- the REPLY loop (ask the model again until its answer is usable) is this graph.
"""

from __future__ import annotations

import json
import operator
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, TypedDict

import litellm
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------------------

# The same instruction τ²'s built-in `llm_agent` uses, so the baseline differs from τ²'s
# reference agent only in what we add (the retry loop), not in the prompt.
AGENT_INSTRUCTION = """\
You are a customer service agent that helps the user according to the <policy> provided below.
In each turn you can either:
- Send a message to the user.
- Make a tool call.
You cannot do both at the same time.

Try to be helpful and always follow the policy. Always make sure you generate valid JSON only."""

# "Policy in the system prompt": the whole domain policy (τ²'s retail rules, a few thousand
# tokens) is pasted in here. Phase 3 gives each specialist only its slice of it.
SYSTEM_PROMPT = "<instructions>\n{instruction}\n</instructions>\n<policy>\n{policy}\n</policy>"

# Sent once, only on the retry call; never kept in the conversation history.
# Why a nudge at all: at temperature 0 the same request tends to give the same bad reply,
# so the retry request has to differ from the first one.
RETRY_NUDGE = (
    "Your previous reply was rejected: {problem}. Reply again with either a message to the "
    "user or one or more tool calls with valid JSON arguments."
)

# LiteLLM model strings start with the provider: "ollama_chat/qwen3.8:27b-q4_K_M" means
# "send to the local Ollama server's chat endpoint". Local models cost nothing (ADR 0001).
LOCAL_PROVIDERS = ("ollama/", "ollama_chat/")

# The function that talks to the model. In production it's `litellm.completion`; tests pass
# a fake with the same keyword arguments (see tests/conftest.py), so no model server is
# needed. This is dependency injection: the graph is handed its model client.
Completion = Callable[..., Any]
"""`litellm.completion`, or a fake with the same signature in tests."""


# ---------------------------------------------------------------------------------------
# Data types: configuration in, one reply out
# ---------------------------------------------------------------------------------------


class BaselineConfig(BaseModel):
    """How the baseline calls its model. Filled from τ²'s run config by the adapter."""

    model: str = Field(description="LiteLLM model string, e.g. ollama_chat/qwen3.8:27b-q4_K_M")
    # e.g. {"temperature": 0.0, "timeout": 300}. `timeout` is the per-call limit (seconds)
    # that ADR 0002 requires: without it a hung Ollama request blocks the episode forever.
    llm_args: dict[str, Any] = Field(
        default_factory=dict, description="Passed to every completion call (temperature...)"
    )
    max_attempts: int = Field(
        default=3, ge=1, description="Model calls per turn before giving up on a valid reply"
    )


class EmptyReplyError(RuntimeError):
    """The model gave no valid reply in `max_attempts` tries; the episode can't go on."""


@dataclass
class ToolCallRequest:
    """One tool call the model asked for. τ² runs it, not us."""

    id: str  # links the call to its result: the tool result message carries the same id
    name: str
    arguments: dict[str, Any]


ToolCallCheck = Callable[[list[ToolCallRequest]], str | None]
"""Returns what is wrong with a reply's tool calls, or None."""


@dataclass
class TurnResult:
    """One valid assistant reply: text for the user, or tool calls, never both or neither."""

    content: str | None
    tool_calls: list[ToolCallRequest]
    attempts: int
    prompt_tokens: int  # summed over every attempt, rejected ones included
    completion_tokens: int
    cost: float | None  # None: a hosted model LiteLLM has no price for
    seconds: float
    problems: list[str]  # why each rejected attempt was rejected
    agent: str = "baseline"  # who produced the reply (the team has several agents)

    @property
    def retries(self) -> int:
        return len(self.problems)


# ---------------------------------------------------------------------------------------
# Graph state
# ---------------------------------------------------------------------------------------


# The state is the graph's shared memory for ONE turn. LangGraph passes it to each node;
# a node returns only the keys it changes (a partial update), and LangGraph merges that
# update into the state before the next node runs.
#
# How a key is merged depends on its type annotation:
# - a plain type (`attempts: int`) is OVERWRITTEN by the update;
# - `Annotated[T, reducer]` is merged with the reducer: `operator.add` means
#   new_value = old_value + update, so tokens and rejection reasons ACCUMULATE across
#   attempts instead of the last attempt's numbers replacing the earlier ones.
#
# `total=False` lets nodes return any subset of the keys.
class TurnState(TypedDict, total=False):
    messages: list[dict[str, Any]]  # system prompt + conversation, read-only in the graph
    valid: bool  # the last attempt produced a reply that can be sent
    content: str | None
    tool_calls: list[ToolCallRequest]
    attempts: int
    problems: Annotated[list[str], operator.add]
    prompt_tokens: Annotated[int, operator.add]
    completion_tokens: Annotated[int, operator.add]
    # Not a reducer: summing has to turn into None as soon as one price is unknown, which
    # `operator.add` can't express. `call_model` computes the running total itself.
    cost: float | None


# ---------------------------------------------------------------------------------------
# Helpers the graph's node uses (plain functions, easy to unit-test on their own)
# ---------------------------------------------------------------------------------------


def system_prompt(policy: str) -> str:
    return SYSTEM_PROMPT.format(instruction=AGENT_INSTRUCTION, policy=policy)


def parse_reply(message: Any) -> tuple[str | None, list[ToolCallRequest], str | None]:
    """Turn a LiteLLM response message into (content, tool_calls, problem).

    `problem` is set when the reply can't be sent: no text and no tool calls, or tool
    arguments that aren't a JSON object. Text sent alongside tool calls is dropped: the
    calls are the action, and τ² rejects a message that has both.
    """
    # The model returns tool arguments as a JSON *string*, e.g. '{"order_id": "#W1"}'.
    # Small local models sometimes produce broken JSON here, so parse defensively.
    calls: list[ToolCallRequest] = []
    for raw in message.tool_calls or []:
        try:
            args = json.loads(raw.function.arguments or "{}")
        except json.JSONDecodeError:
            return None, [], f"tool call {raw.function.name!r} had arguments that aren't JSON"
        if not isinstance(args, dict):  # valid JSON, but e.g. a list: tools take named args
            return None, [], f"tool call {raw.function.name!r} arguments aren't a JSON object"
        calls.append(ToolCallRequest(id=raw.id or "", name=raw.function.name, arguments=args))
    if calls:
        # Any text next to the calls ("Let me look that up") is dropped on purpose.
        return None, calls, None
    # No tool calls: the reply must be a message to the user. Whitespace-only counts as
    # empty, the failure the spike saw at the write step (ADR 0001).
    content = (message.content or "").strip()
    if not content:
        return None, [], "it was empty"
    return content, [], None


def response_cost(model: str, response: Any) -> float | None:
    if model.startswith(LOCAL_PROVIDERS):
        return 0.0  # local models are free (ADR 0001)
    try:
        # LiteLLM keeps a price table per hosted model and multiplies it by the usage.
        return float(litellm.completion_cost(completion_response=response))
    except Exception:
        return None  # unknown price: report it as unknown, never as free


# ---------------------------------------------------------------------------------------
# The graph
# ---------------------------------------------------------------------------------------


def build_graph(
    config: BaselineConfig,
    tools: list[dict[str, Any]],
    complete: Completion,
    check: ToolCallCheck | None = None,
) -> Any:
    """Compile the per-turn graph. `tools` are OpenAI function schemas.

    `check` can reject well-formed tool calls too; the model then gets the usual nudge.
    """

    # NODE: one model call = one attempt. `config`, `tools` and `complete` come from the
    # enclosing function (a closure), so the node itself only takes the state.
    def call_model(state: TurnState) -> TurnState:
        messages = state["messages"]
        problems = state.get("problems", [])
        if problems:
            # This is a retry: tell the model what was wrong with its last reply. The nudge
            # goes into THIS request only; state["messages"] is left unchanged.
            nudge = RETRY_NUDGE.format(problem=problems[-1])
            messages = [*messages, {"role": "user", "content": nudge}]

        # The actual model call. `tools` are the JSON schemas of every τ² retail tool; the
        # model can answer with text or with requests to call some of them.
        # `tool_choice="auto"` lets the model pick between the two.
        response = complete(
            model=config.model,
            messages=messages,
            tools=tools or None,
            tool_choice="auto" if tools else None,
            **config.llm_args,  # temperature, timeout, think...
        )

        content, calls, problem = parse_reply(response.choices[0].message)
        if problem is None and calls and check is not None:
            problem = check(calls)
        usage = getattr(response, "usage", None)
        cost = response_cost(config.model, response)
        previous = state.get("cost", 0.0)
        attempts = state.get("attempts", 0) + 1

        # The partial update. The two token keys have the `operator.add` reducer, so these
        # numbers are ADDED to the totals from earlier attempts.
        update: TurnState = {
            "attempts": attempts,
            "prompt_tokens": getattr(usage, "prompt_tokens", 0) or 0,
            "completion_tokens": getattr(usage, "completion_tokens", 0) or 0,
            # every attempt is paid for; one unknown price makes the total unknown
            "cost": None if cost is None or previous is None else previous + cost,
        }
        if problem is None:
            update |= {"valid": True, "content": content, "tool_calls": calls}
        else:
            update["problems"] = [problem]  # appended to the list by the reducer
        return update

    # CONDITIONAL EDGE: runs after every `call_model` and returns the name of the next node.
    # This is the bound on the reply loop: it can't run more than `max_attempts` times.
    def route(state: TurnState) -> str:
        if state.get("valid") or state["attempts"] >= config.max_attempts:
            return END
        return "call_model"

    # Wiring: START -> call_model -> (route decides) -> call_model again, or END.
    graph = StateGraph(TurnState)
    graph.add_node("call_model", call_model)
    graph.add_edge(START, "call_model")
    # The list names every node `route` may return, so LangGraph can validate the graph
    # (and draw it) before it runs.
    graph.add_conditional_edges("call_model", route, ["call_model", END])
    # compile() checks the wiring and returns a runnable with .invoke(state).
    return graph.compile()


# ---------------------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------------------


class BaselineAgent:
    """Produces the next assistant reply for a conversation. Holds no conversation state."""

    def __init__(
        self,
        config: BaselineConfig,
        policy: str,
        tools: list[dict[str, Any]],
        complete: Completion | None = None,
    ) -> None:
        # Done once per episode: the prompt and the compiled graph are the same every turn.
        self.config = config
        self.system_prompt = system_prompt(policy)
        self._graph = build_graph(config, tools, complete or litellm.completion)

    def run_turn(self, conversation: list[dict[str, Any]]) -> TurnResult:
        """Next reply to `conversation` (OpenAI-format dicts, without the system prompt)."""
        start = time.perf_counter()
        # The graph starts from a fresh state every turn. Nothing carries over between
        # turns except what's in `conversation`: the agent is stateless, and the caller
        # (τ²'s adapter) keeps the history.
        initial: TurnState = {
            "messages": [{"role": "system", "content": self.system_prompt}, *conversation],
            "valid": False,
            "attempts": 0,
            "problems": [],
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cost": 0.0,
        }
        # invoke() runs the graph to END and returns the final state. Each node run is one
        # "super-step"; the recursion limit caps them. One super-step per attempt, so
        # max_attempts + 1 is never reached unless `route` has a bug, and then LangGraph
        # raises instead of looping forever.
        final: TurnState = self._graph.invoke(
            initial, {"recursion_limit": self.config.max_attempts + 1}
        )
        if not final["valid"]:
            # Every attempt failed. Raising (rather than sending a filler text) ends the
            # episode: the exception propagates out of τ²'s run_simulation, and the eval
            # runner records an ERROR episode, reported apart from failed tasks (ADR 0003).
            raise EmptyReplyError(
                f"no valid reply after {final['attempts']} attempts: {final['problems']}"
            )
        return TurnResult(
            content=final["content"],
            tool_calls=final["tool_calls"],
            attempts=final["attempts"],
            prompt_tokens=final["prompt_tokens"],
            completion_tokens=final["completion_tokens"],
            cost=final["cost"],
            seconds=time.perf_counter() - start,
            problems=final["problems"],
        )
