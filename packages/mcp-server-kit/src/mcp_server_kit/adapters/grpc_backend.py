"""A `ToolBackend` that turns a tool call into a unary gRPC call.

Convention, for every RPC of the given services: the tool is the RPC name in snake_case;
the request's fields are the tool's arguments, plus `episode_id`; a message field (such as
an address) takes its own fields from the flat arguments; the response has `result_json`.
A failed call with trailing metadata `opsdesk-tool-error: true` is a tool result.
"""

from collections.abc import Mapping, Sequence
from typing import Any

import grpc
from google.protobuf.descriptor import ServiceDescriptor
from google.protobuf.message_factory import GetMessageClass
from mcp.shared.exceptions import MCPError
from mcp_types import INTERNAL_ERROR

from mcp_server_kit.idempotency import ToolOutcome

TOOL_ERROR_KEY = "opsdesk-tool-error"


def _snake(name: str) -> str:
    return "".join(f"_{c.lower()}" if c.isupper() else c for c in name).lstrip("_")


class GrpcToolBackend:
    def __init__(
        self,
        channel: grpc.aio.Channel,
        services: Sequence[ServiceDescriptor],
        deadline_seconds: float,
    ) -> None:
        self._deadline = deadline_seconds
        self._rpcs: dict[str, tuple[Any, Any]] = {}
        for service in services:
            for method in service.methods:
                request_cls = GetMessageClass(method.input_type)
                response_cls = GetMessageClass(method.output_type)
                stub = channel.unary_unary(
                    f"/{service.full_name}/{method.name}",
                    request_serializer=request_cls.SerializeToString,
                    response_deserializer=response_cls.FromString,
                )
                self._rpcs[_snake(method.name)] = (stub, request_cls)

    @property
    def tool_names(self) -> set[str]:
        return set(self._rpcs)

    async def call(self, tool: str, arguments: Mapping[str, Any], episode_id: str) -> ToolOutcome:
        stub, request_cls = self._rpcs[tool]
        fields: dict[str, Any] = {"episode_id": episode_id}
        for field in request_cls.DESCRIPTOR.fields:
            if field.message_type is not None:
                nested = field.message_type.fields
                fields[field.name] = {f.name: arguments[f.name] for f in nested}
            elif field.name != "episode_id":
                fields[field.name] = arguments[field.name]
        try:
            request = request_cls(**fields)
        except ValueError as e:  # e.g. a lone surrogate: bad input, not an outage
            return ToolOutcome(text=f"Error: {e}", is_error=True, rejected=True)
        try:
            response = await stub(request, timeout=self._deadline)
        except grpc.aio.AioRpcError as e:
            if (TOOL_ERROR_KEY, "true") in tuple(e.trailing_metadata() or ()):
                return ToolOutcome(text=f"Error: {e.details()}", is_error=True)
            # The platform failed: a protocol error, never text the model reads as a result.
            raise MCPError(INTERNAL_ERROR, f"backend {e.code().name}: {e.details()}") from e
        return ToolOutcome(text=response.result_json)
