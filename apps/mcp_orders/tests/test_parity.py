"""MCP client -> MCP servers -> gRPC -> domain service gives exactly τ²'s own strings.

Also guards the tools.json files against drift from τ²'s tool schemas.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import grpc
import pytest
import uvicorn
from domain_service.episodes import EpisodeStore
from domain_service.server import DomainServiceSettings, build_server
from mcp.client import Client
from mcp.shared.exceptions import MCPError
from mcp_billing import server as billing
from mcp_orders import server as orders
from mcp_server_kit import EPISODE_ID_META, IDEMPOTENCY_KEY_META, load_tools
from mcp_server_kit.adapters.grpc_backend import GrpcToolBackend
from mcp_server_kit.adapters.memory_idempotency import MemoryIdempotencyStore
from starlette.applications import Starlette
from tau2.data_model.message import ToolCall
from tau2.domains.retail.data_model import RetailDB
from tau2.domains.retail.environment import get_environment
from tau2.environment.toolkit import ToolType

FIXTURE = Path(__file__).parents[2] / "domain_service/tests/fixtures/retail_db_small.json"


def test_tool_definitions_are_tau2s() -> None:
    env = get_environment(db=RetailDB.load(str(FIXTURE)), policy="")
    expected = {t.name: t.openai_schema["function"] for t in env.get_tools()}
    served = [*load_tools(orders.SERVER.tools_file), *load_tools(billing.SERVER.tools_file)]
    # Everything but the two generic tools, which touch no domain state (ADR 0005).
    assert {t.name for t in served} == set(expected) - {"calculate", "transfer_to_human_agents"}
    for tool in served:
        assert tool.write == (env.tools.tool_type(tool.name) == ToolType.WRITE), tool.name
        assert tool.description == expected[tool.name]["description"], tool.name
        assert tool.input_schema == expected[tool.name]["parameters"], tool.name


USER = "ivan_santos_6635"
PENDING, DELIVERED = "#W8770097", "#W6893533"
PAYPAL = "paypal_6151711"
ADDRESS = {
    "address1": "1 Test St",
    "address2": "",
    "city": "Austin",
    "state": "TX",
    "country": "USA",
    "zip": "78701",
}
# All 14 tools, in order, successes and τ² tool errors both.
CALLS: list[tuple[str, dict[str, Any]]] = [
    ("find_user_id_by_email", {"email": "ivan.santos3158@example.com"}),
    ("find_user_id_by_name_zip", {"first_name": "Ivan", "last_name": "Santos", "zip": "75277"}),
    ("get_user_details", {"user_id": USER}),
    ("get_order_details", {"order_id": PENDING}),
    ("get_order_details", {"order_id": "#W0000000"}),
    ("get_product_details", {"product_id": "4794339885"}),
    ("get_item_details", {"item_id": "4274709903"}),
    ("list_all_product_types", {}),
    ("modify_pending_order_address", {"order_id": PENDING, **ADDRESS}),
    ("modify_user_address", {"user_id": USER, **ADDRESS}),
    (
        "modify_pending_order_items",
        {
            "order_id": PENDING,
            "item_ids": ["4274709903"],
            "new_item_ids": ["1793929609"],
            "payment_method_id": PAYPAL,
        },
    ),
    ("modify_pending_order_payment", {"order_id": PENDING, "payment_method_id": PAYPAL}),
    (
        "exchange_delivered_order_items",
        {
            "order_id": DELIVERED,
            "item_ids": ["1646531091"],
            "new_item_ids": ["9580569596"],
            "payment_method_id": PAYPAL,
        },
    ),
    (
        "return_delivered_order_items",
        {"order_id": DELIVERED, "item_ids": ["1646531091"], "payment_method_id": PAYPAL},
    ),
    ("cancel_pending_order", {"order_id": PENDING, "reason": "no longer needed"}),
]


@asynccontextmanager
async def mcp_client(app: Starlette) -> AsyncIterator[Client]:
    """The app on a real HTTP port, and the SDK's own client connected to it."""
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        async with Client(f"http://127.0.0.1:{port}/mcp") as client:
            yield client
    finally:
        server.should_exit = True
        await task


async def test_every_tool_through_mcp_returns_exactly_what_tau2_returns() -> None:
    base_db = RetailDB.load(str(FIXTURE))
    reference = get_environment(db=base_db, policy="")
    store = EpisodeStore(base_db)
    domain, _, port = build_server(store, DomainServiceSettings(port=0))
    domain.start()
    store.start("ep1")
    target = f"localhost:{port}"
    idempotency = MemoryIdempotencyStore()
    errors = 0
    try:
        async with (
            mcp_client(
                orders.SERVER.create_app(orders.Settings(domain_target=target), idempotency, None)
            ) as a,
            mcp_client(
                billing.SERVER.create_app(billing.Settings(domain_target=target), idempotency, None)
            ) as b,
        ):
            owners = {t.name: c for c in (a, b) for t in (await c.list_tools()).tools}
            assert {name for name, _ in CALLS} == set(owners)
            for step, (name, arguments) in enumerate(CALLS):
                expected = reference.get_response(ToolCall(id="x", name=name, arguments=arguments))
                meta: Any = {EPISODE_ID_META: "ep1", IDEMPOTENCY_KEY_META: f"key-{step}"}
                got = await owners[name].call_tool(name, arguments, meta=meta)
                block = got.content[0]
                assert block.type == "text"
                assert block.text == expected.content, name
                assert got.is_error == expected.error, name
                errors += expected.error
            # A retry of an earlier write gets the first result back. Run again, τ² would
            # refuse it: the order is no longer plain "pending".
            step = next(i for i, (n, _) in enumerate(CALLS) if n == "modify_pending_order_items")
            name, arguments = CALLS[step]
            meta = {EPISODE_ID_META: "ep1", IDEMPOTENCY_KEY_META: f"key-{step}"}
            retry = await owners[name].call_tool(name, arguments, meta=meta)
            assert not retry.is_error
            # A platform failure is a protocol error, never text the model reads.
            with pytest.raises(MCPError, match="FAILED_PRECONDITION"):
                await owners["get_user_details"].call_tool(
                    "get_user_details", {"user_id": USER}, meta={EPISODE_ID_META: "never-started"}
                )
        # Input protobuf can't encode is the tool saying no, not an outage. Tested on the
        # backend: the SDK's client can't send a lone surrogate, though raw JSON can.
        async with grpc.aio.insecure_channel(target) as channel:
            backend = GrpcToolBackend(channel, orders.SERVER.services, 5.0)
            bad = await backend.call("get_order_details", {"order_id": "\ud800"}, "ep1")
        assert bad.is_error
    finally:
        domain.stop(None)
    assert errors >= 3
