"""Benchmark mode (ADR 0002, option A): the baseline plugged into τ²-bench as an agent.

τ² owns the episode: it runs the tools, plays the user and scores the result. Each turn it
hands this agent the latest user message or tool result(s) and expects one
`AssistantMessage` back. Register once per process, then select the agent by name in τ²'s
run config (`TextRunConfig(agent=AGENT_NAME, llm_agent=..., llm_args_agent=...)`).
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel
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

from orchestrator.baseline import BaselineAgent, BaselineConfig, Completion

AGENT_NAME = "opsdesk_baseline"


class Tau2AgentState(BaseModel):
    """Everything the agent has seen and said this episode (τ² keeps it between turns)."""

    messages: list[APICompatibleMessage]


class Tau2BaselineAgent(HalfDuplexAgent[Tau2AgentState]):
    def __init__(self, tools: list[Tool], domain_policy: str, agent: BaselineAgent) -> None:
        super().__init__(tools=tools, domain_policy=domain_policy)
        self.agent = agent

    def get_init_state(self, message_history: list[Message] | None = None) -> Tau2AgentState:
        return Tau2AgentState(messages=list(message_history or []))

    def generate_next_message(
        self, message: ValidAgentInputMessage, state: Tau2AgentState
    ) -> tuple[AssistantMessage, Tau2AgentState]:
        if isinstance(message, MultiToolMessage):
            state.messages.extend(message.tool_messages)
        else:
            state.messages.append(message)
        turn = self.agent.run_turn(to_litellm_messages(state.messages))
        reply = AssistantMessage(
            role="assistant",
            content=turn.content,
            tool_calls=[
                ToolCall(id=c.id, name=c.name, arguments=c.arguments) for c in turn.tool_calls
            ]
            or None,
            cost=turn.cost,
            usage={
                "prompt_tokens": turn.prompt_tokens,
                "completion_tokens": turn.completion_tokens,
            },
            generation_time_seconds=turn.seconds,
            # the eval runner sums reply_retries over an episode's messages
            raw_data={
                "reply_attempts": turn.attempts,
                "reply_retries": turn.retries,
                "rejected": turn.problems,
            },
        )
        state.messages.append(reply)
        return reply, state


def create_agent(
    tools: list[Tool], domain_policy: str, complete: Completion | None = None, **kwargs: Any
) -> Tau2BaselineAgent:
    """τ²'s agent factory: called once per episode with the run config's `llm`/`llm_args`."""
    config = BaselineConfig(model=kwargs["llm"], llm_args=dict(kwargs.get("llm_args") or {}))
    schemas = [tool.openai_schema for tool in tools]
    agent = BaselineAgent(config, domain_policy, schemas, complete)
    return Tau2BaselineAgent(tools, domain_policy, agent)


def register() -> None:
    """Make `AGENT_NAME` available to τ². Safe to call more than once."""
    if AGENT_NAME not in registry.get_agents():
        registry.register_agent_factory(create_agent, AGENT_NAME)
