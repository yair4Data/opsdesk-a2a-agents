"""Fake LiteLLM completions: real `ModelResponse` objects, no model server."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
from litellm import ModelResponse
from litellm.types.utils import ChatCompletionMessageToolCall, Choices, Function, Message, Usage


def reply(content: str | None = None, *calls: tuple[str, Any]) -> ModelResponse:
    """A model response with text and/or tool calls `(name, args)`; str args are sent raw."""
    tool_calls = [
        ChatCompletionMessageToolCall(
            id=f"call_{i}",
            type="function",
            function=Function(
                name=name, arguments=args if isinstance(args, str) else json.dumps(args)
            ),
        )
        for i, (name, args) in enumerate(calls)
    ]
    message = Message(role="assistant", content=content, tool_calls=tool_calls or None)
    return ModelResponse(
        model="fake",
        choices=[Choices(index=0, finish_reason="stop", message=message)],
        usage=Usage(prompt_tokens=100, completion_tokens=10, total_tokens=110),
    )


class FakeCompletion:
    """Returns the scripted responses in order and records every request."""

    def __init__(self, *responses: ModelResponse) -> None:
        self.responses = list(responses)
        self.requests: list[dict[str, Any]] = []

    def __call__(self, **request: Any) -> ModelResponse:
        self.requests.append(request)
        return self.responses.pop(0)


@pytest.fixture
def fake() -> type[FakeCompletion]:
    """`fake(reply(...), ...)`: a completion function returning those responses in order."""
    return FakeCompletion


@pytest.fixture(name="reply")
def reply_fixture() -> Callable[..., ModelResponse]:
    return reply
