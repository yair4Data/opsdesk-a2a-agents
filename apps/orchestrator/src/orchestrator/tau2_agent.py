"""Benchmark mode (ADR 0002, option A): the baseline plugged into τ²-bench as an agent.

τ² owns the episode: it runs the tools, plays the user and scores the result. Each turn it
hands this agent the latest user message or tool result(s) and expects one
`AssistantMessage` back. Register once per process, then select the agent by name in τ²'s
run config (`TextRunConfig(agent=AGENT_NAME, llm_agent=..., llm_args_agent=...)`).

THE FLOW OF ONE EPISODE (what τ² does, and where this file comes in):

1. Our runner calls `register()`, so τ² knows the name "opsdesk_baseline".
2. τ² builds the episode: it looks up the factory by that name and calls `create_agent(...)`
   with the domain's tools, its policy text and the run config's model settings.
3. τ² calls `get_init_state()` once, then sends its fixed greeting
   ("Hi! How can I help you today?") to the user simulator.
4. On each turn τ² calls `generate_next_message(message, state)`. `message` is either
   - a UserMessage: what the simulated customer said, or
   - a ToolMessage / MultiToolMessage: the results of the tool calls we asked for last turn.
5. We return an AssistantMessage:
   - with text: τ² passes it to the user simulator, which answers on the next turn;
   - with tool calls: τ² runs them against its retail database and sends us the results.
6. The episode ends when the user simulator says ###STOP###, a step or time limit is hit,
   or we raise. τ² then scores the conversation (ADR 0002).

This file only translates between τ²'s message types and the plain dicts the baseline
uses. Everything about *how* the reply is produced is in baseline.py.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field
from tau2.agent.base_agent import HalfDuplexAgent, ValidAgentInputMessage
from tau2.data_model.message import (
    APICompatibleMessage,
    AssistantMessage,
    Message,
    MultiToolMessage,
    ToolCall,
)
from tau2.environment.tool import Tool
from tau2.registry import registry
from tau2.utils.llm_utils import to_litellm_messages

from orchestrator.baseline import BaselineAgent, BaselineConfig, Completion, TurnResult
from orchestrator.team import TeamAgent, TeamState

# The name you put in TextRunConfig(agent=...). τ²'s own agent is "llm_agent".
AGENT_NAME = "opsdesk_baseline"
TEAM_AGENT_NAME = "opsdesk_team"


class Tau2AgentState(BaseModel):
    """Everything the agent has seen and said this episode (τ² keeps it between turns)."""

    # τ² message objects, in order: user, assistant, tool, assistant, user, ...
    # This is the conversation memory. τ² stores this object and hands it back every turn,
    # which is why BaselineAgent itself can stay stateless.
    messages: list[APICompatibleMessage]
    team: TeamState = Field(default_factory=TeamState)  # unused by the baseline


# HalfDuplexAgent is τ²'s base class for turn-based (text) agents: one side speaks at a
# time. Subclasses implement two methods, `get_init_state` and `generate_next_message`.
# The type parameter tells τ² what our state object looks like.
class Tau2BaselineAgent(HalfDuplexAgent[Tau2AgentState]):
    def __init__(self, tools: list[Tool], domain_policy: str, agent: BaselineAgent) -> None:
        super().__init__(tools=tools, domain_policy=domain_policy)
        self.agent = agent

    def get_init_state(self, message_history: list[Message] | None = None) -> Tau2AgentState:
        # Normally empty. τ² passes a history only when it resumes from a saved
        # conversation.
        return Tau2AgentState(messages=list(message_history or []))

    def _run_turn(self, conversation: list[dict[str, Any]], state: Tau2AgentState) -> TurnResult:
        return self.agent.run_turn(conversation)

    def generate_next_message(
        self, message: ValidAgentInputMessage, state: Tau2AgentState
    ) -> tuple[AssistantMessage, Tau2AgentState]:
        # 1. Record what just arrived. When we asked for several tool calls at once, τ²
        #    bundles their results in one MultiToolMessage; the model API wants one "tool"
        #    message per result, so unpack it.
        if isinstance(message, MultiToolMessage):
            state.messages.extend(message.tool_messages)
        else:
            state.messages.append(message)

        # 2. Convert τ² messages to the OpenAI-style dicts LiteLLM takes (τ²'s own
        #    converter, so the model sees exactly what τ²'s built-in agent would send),
        #    and ask the baseline for the next reply. This is where the LangGraph graph runs.
        turn = self._run_turn(to_litellm_messages(state.messages), state)

        # 3. Convert the reply back into τ²'s AssistantMessage. τ² validates it: exactly one
        #    of text or tool calls, which the baseline already guarantees.
        reply = AssistantMessage(
            role="assistant",
            content=turn.content,
            tool_calls=[
                ToolCall(id=c.id, name=c.name, arguments=c.arguments) for c in turn.tool_calls
            ]
            or None,  # τ² expects None, not an empty list, for "no tool calls"
            # cost/usage/time end up in τ²'s saved simulation, where the runner reads them
            cost=turn.cost,
            usage={
                "prompt_tokens": turn.prompt_tokens,
                "completion_tokens": turn.completion_tokens,
            },
            generation_time_seconds=turn.seconds,
            # raw_data is a free-form dict τ² stores with the message: the place for our
            # own per-turn diagnostics.
            # the eval runner sums reply_retries over an episode's messages
            raw_data={
                "reply_attempts": turn.attempts,
                "reply_retries": turn.retries,
                "rejected": turn.problems,
                "agent": turn.agent,  # stored as turn.agent_name
            },
        )

        # 4. Our own reply is part of the history too, so the next turn's model call sees it.
        state.messages.append(reply)
        return reply, state


class Tau2TeamAgent(Tau2BaselineAgent):
    """The specialists (team.py). τ² sees one agent; which one spoke is in `raw_data`."""

    def __init__(self, tools: list[Tool], domain_policy: str, team: TeamAgent) -> None:
        HalfDuplexAgent.__init__(self, tools=tools, domain_policy=domain_policy)
        self.team = team

    def _run_turn(self, conversation: list[dict[str, Any]], state: Tau2AgentState) -> TurnResult:
        turn, state.team = self.team.run_turn(conversation, state.team)
        return turn


def create_team_agent(
    tools: list[Tool], domain_policy: str, complete: Completion | None = None, **kwargs: Any
) -> Tau2TeamAgent:
    config = BaselineConfig(model=kwargs["llm"], llm_args=dict(kwargs.get("llm_args") or {}))
    schemas = [tool.openai_schema for tool in tools]
    return Tau2TeamAgent(tools, domain_policy, TeamAgent(config, domain_policy, schemas, complete))


def create_agent(
    tools: list[Tool], domain_policy: str, complete: Completion | None = None, **kwargs: Any
) -> Tau2BaselineAgent:
    """τ²'s agent factory: called once per episode with the run config's `llm`/`llm_args`."""
    # τ² passes more keyword arguments than we use (task, audio settings...); **kwargs
    # absorbs them. `complete` is never passed by τ²: only tests set it, to inject a fake.
    config = BaselineConfig(model=kwargs["llm"], llm_args=dict(kwargs.get("llm_args") or {}))
    # τ² Tool objects wrap real Python functions; the model only needs their JSON schemas
    # (name, description, parameters). τ² keeps the functions and runs them itself.
    schemas = [tool.openai_schema for tool in tools]
    agent = BaselineAgent(config, domain_policy, schemas, complete)
    return Tau2BaselineAgent(tools, domain_policy, agent)


def register() -> None:
    """Make our agents available to τ² by name. Safe to call more than once."""
    # τ²'s registry is a process-wide global and raises on a duplicate name, hence the check.
    # Registering a factory is how outside code adds an agent without editing τ² (ADR 0002).
    for name, factory in ((AGENT_NAME, create_agent), (TEAM_AGENT_NAME, create_team_agent)):
        if name not in registry.get_agents():
            registry.register_agent_factory(factory, name)
