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

AGENT_INSTRUCTION = """\
You are a customer service agent that helps the user according to the <policy> provided below.
In each turn you can either:
- Send a message to the user.
- Make a tool call.
You cannot do both at the same time.

Try to be helpful and always follow the policy. Always make sure you generate valid JSON only."""

SYSTEM_PROMPT = "<instructions>\n{instruction}\n</instructions>\n<policy>\n{policy}\n</policy>"

# Sent once, only on the retry call; never kept in the conversation history.
RETRY_NUDGE = (
    "Your previous reply was rejected: {problem}. Reply again with either a message to the "
    "user or one or more tool calls with valid JSON arguments."
)

LOCAL_PROVIDERS = ("ollama/", "ollama_chat/")

Completion = Callable[..., Any]
"""`litellm.completion`, or a fake with the same signature in tests."""


class BaselineConfig(BaseModel):
    """How the baseline calls its model. Filled from τ²'s run config by the adapter."""

    model: str = Field(description="LiteLLM model string, e.g. ollama_chat/qwen3.8:27b-q4_K_M")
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
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class TurnResult:
    """One valid assistant reply: text for the user, or tool calls, never both or neither."""

    content: str | None
    tool_calls: list[ToolCallRequest]
    attempts: int
    prompt_tokens: int
    completion_tokens: int
    cost: float | None  # None: a hosted model LiteLLM has no price for
    seconds: float
    problems: list[str]  # why each rejected attempt was rejected

    @property
    def retries(self) -> int:
        return self.attempts - 1


class TurnState(TypedDict, total=False):
    messages: list[dict[str, Any]]  # system prompt + conversation, read-only in the graph
    valid: bool  # the last attempt produced a reply that can be sent
    content: str | None
    tool_calls: list[ToolCallRequest]
    attempts: int
    problems: Annotated[list[str], operator.add]
    prompt_tokens: Annotated[int, operator.add]
    completion_tokens: Annotated[int, operator.add]
    cost: float | None


def system_prompt(policy: str) -> str:
    return SYSTEM_PROMPT.format(instruction=AGENT_INSTRUCTION, policy=policy)


def parse_reply(message: Any) -> tuple[str | None, list[ToolCallRequest], str | None]:
    """Turn a LiteLLM response message into (content, tool_calls, problem).

    `problem` is set when the reply can't be sent: no text and no tool calls, or tool
    arguments that aren't a JSON object. Text sent alongside tool calls is dropped: the
    calls are the action, and τ² rejects a message that has both.
    """
    calls: list[ToolCallRequest] = []
    for raw in message.tool_calls or []:
        try:
            args = json.loads(raw.function.arguments or "{}")
        except json.JSONDecodeError:
            return None, [], f"tool call {raw.function.name!r} had arguments that aren't JSON"
        if not isinstance(args, dict):
            return None, [], f"tool call {raw.function.name!r} arguments aren't a JSON object"
        calls.append(ToolCallRequest(id=raw.id or "", name=raw.function.name, arguments=args))
    if calls:
        return None, calls, None
    content = (message.content or "").strip()
    if not content:
        return None, [], "it was empty"
    return content, [], None


def response_cost(model: str, response: Any) -> float | None:
    if model.startswith(LOCAL_PROVIDERS):
        return 0.0  # local models are free (ADR 0001)
    try:
        return float(litellm.completion_cost(completion_response=response))
    except Exception:
        return None  # unknown price: report it as unknown, never as free


def build_graph(config: BaselineConfig, tools: list[dict[str, Any]], complete: Completion) -> Any:
    """Compile the per-turn graph. `tools` are OpenAI function schemas."""

    def call_model(state: TurnState) -> TurnState:
        messages = state["messages"]
        problems = state.get("problems", [])
        if problems:
            nudge = RETRY_NUDGE.format(problem=problems[-1])
            messages = [*messages, {"role": "user", "content": nudge}]
        response = complete(
            model=config.model,
            messages=messages,
            tools=tools or None,
            tool_choice="auto" if tools else None,
            **config.llm_args,
        )
        content, calls, problem = parse_reply(response.choices[0].message)
        usage = getattr(response, "usage", None)
        cost = response_cost(config.model, response)
        previous = state.get("cost", 0.0)
        attempts = state.get("attempts", 0) + 1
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
            update["problems"] = [problem]
        return update

    def route(state: TurnState) -> str:
        if state.get("valid") or state["attempts"] >= config.max_attempts:
            return END
        return "call_model"

    graph = StateGraph(TurnState)
    graph.add_node("call_model", call_model)
    graph.add_edge(START, "call_model")
    graph.add_conditional_edges("call_model", route, ["call_model", END])
    return graph.compile()


class BaselineAgent:
    """Produces the next assistant reply for a conversation. Holds no conversation state."""

    def __init__(
        self,
        config: BaselineConfig,
        policy: str,
        tools: list[dict[str, Any]],
        complete: Completion | None = None,
    ) -> None:
        self.config = config
        self.system_prompt = system_prompt(policy)
        self._graph = build_graph(config, tools, complete or litellm.completion)

    def run_turn(self, conversation: list[dict[str, Any]]) -> TurnResult:
        """Next reply to `conversation` (OpenAI-format dicts, without the system prompt)."""
        start = time.perf_counter()
        initial: TurnState = {
            "messages": [{"role": "system", "content": self.system_prompt}, *conversation],
            "valid": False,
            "attempts": 0,
            "problems": [],
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "cost": 0.0,
        }
        # one super-step per attempt; the limit only guards against a routing bug
        final: TurnState = self._graph.invoke(
            initial, {"recursion_limit": self.config.max_attempts + 1}
        )
        if not final["valid"]:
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
