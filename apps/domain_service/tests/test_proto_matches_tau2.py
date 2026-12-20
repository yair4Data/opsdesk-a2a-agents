"""domain.proto must mirror tau2's retail tools: one RPC per domain tool, same arguments.

Catches drift both ways: a tau2 upgrade that adds or changes a tool, or a proto edit that
drops an argument. Generic tools (calculate, transfer_to_human_agents) touch no domain
state, so they stay out of the proto (ADR 0005).
"""

import inspect

from opsdesk.v1 import domain_pb2
from tau2.domains.retail.tools import RetailTools
from tau2.environment.toolkit import TOOL_ATTR, TOOL_TYPE_ATTR, ToolType

ADDRESS_ARGS = {"address1", "address2", "city", "state", "country", "zip"}


def _domain_tools() -> dict[str, set[str]]:
    """Map each READ/WRITE retail tool to its argument names."""
    tools = {}
    for name, func in inspect.getmembers(RetailTools, inspect.isfunction):
        if getattr(func, TOOL_ATTR, False) and getattr(func, TOOL_TYPE_ATTR) in {
            ToolType.READ,
            ToolType.WRITE,
        }:
            tools[name] = set(inspect.signature(func).parameters) - {"self"}
    return tools


def _rpcs() -> dict[str, set[str]]:
    """Map each non-lifecycle RPC (as snake_case) to its request's tool-argument names."""
    rpcs = {}
    for service in domain_pb2.DESCRIPTOR.services_by_name.values():
        if service.name == "EpisodeService":
            continue
        for method in service.methods:
            snake = "".join(f"_{c.lower()}" if c.isupper() else c for c in method.name)
            args = {f.name for f in method.input_type.fields} - {"episode_id"}
            if "address" in args:  # proto groups tau2's six flat address args
                args = (args - {"address"}) | ADDRESS_ARGS
            rpcs[snake.lstrip("_")] = args
    return rpcs


def test_every_domain_tool_has_one_rpc_with_the_same_arguments() -> None:
    tools = _domain_tools()
    assert len(tools) == 14  # guard: the filter above really found tau2's tools
    assert _rpcs() == tools


def test_every_request_carries_episode_id() -> None:
    for message in domain_pb2.DESCRIPTOR.message_types_by_name.values():
        if message.name.endswith("Request"):
            assert message.fields_by_name["episode_id"].number == 1, message.name
