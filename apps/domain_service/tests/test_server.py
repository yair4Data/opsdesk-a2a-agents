"""The domain service over a real gRPC channel (in-process server, no Docker, no τ² data dir).

The central check is parity: every RPC must give exactly the string τ²'s own environment
gives for the same call, because τ²'s replay scoring compares them byte for byte.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import grpc
import pytest
from domain_service.episodes import EpisodeStore
from domain_service.server import (
    TOOL_ERROR_KEY,
    DomainServiceSettings,
    build_server,
    status_for,
    tool_arguments,
)
from grpc_health.v1 import health_pb2, health_pb2_grpc
from opsdesk.v1 import domain_pb2 as pb
from opsdesk.v1 import domain_pb2_grpc as rpc
from tau2.data_model.message import ToolCall
from tau2.domains.retail.data_model import RetailDB
from tau2.domains.retail.environment import get_environment

FIXTURE = Path(__file__).parent / "fixtures" / "retail_db_small.json"
USER = "ivan_santos_6635"
PENDING, DELIVERED = "#W8770097", "#W6893533"
PAYPAL = "paypal_6151711"
T = 5.0  # deadline for every test call


@pytest.fixture(scope="module")
def base_db() -> RetailDB:
    return RetailDB.load(str(FIXTURE))


@pytest.fixture
def channel(base_db: RetailDB) -> Iterator[grpc.Channel]:
    server, _, port = build_server(EpisodeStore(base_db), DomainServiceSettings(port=0))
    server.start()
    with grpc.insecure_channel(f"localhost:{port}") as ch:
        yield ch
    server.stop(None)


def start(channel: grpc.Channel, episode_id: str = "ep1") -> str:
    rpc.EpisodeServiceStub(channel).StartEpisode(
        pb.StartEpisodeRequest(episode_id=episode_id), timeout=T
    )
    return episode_id


ADDRESS = pb.Address(
    address1="1 Test St", address2="", city="Austin", state="TX", country="USA", zip="78701"
)

# (service stub class, RPC name, request fields), in the order they run. Covers all 14
# tool RPCs, successes and τ² tool errors both.
CALLS: list[tuple[Any, str, dict[str, Any]]] = [
    (rpc.AccountServiceStub, "FindUserIdByEmail", {"email": "ivan.santos3158@example.com"}),
    (
        rpc.AccountServiceStub,
        "FindUserIdByNameZip",
        {"first_name": "Ivan", "last_name": "Santos", "zip": "75277"},
    ),
    (rpc.AccountServiceStub, "GetUserDetails", {"user_id": USER}),
    (rpc.OrderServiceStub, "GetOrderDetails", {"order_id": PENDING}),
    (rpc.OrderServiceStub, "GetOrderDetails", {"order_id": "#W0000000"}),  # not found
    (rpc.OrderServiceStub, "GetProductDetails", {"product_id": "4794339885"}),
    (rpc.OrderServiceStub, "GetItemDetails", {"item_id": "4274709903"}),
    (rpc.OrderServiceStub, "ListAllProductTypes", {}),
    (rpc.OrderServiceStub, "ModifyPendingOrderAddress", {"order_id": PENDING, "address": ADDRESS}),
    (rpc.AccountServiceStub, "ModifyUserAddress", {"user_id": USER, "address": ADDRESS}),
    (
        rpc.OrderServiceStub,
        "ModifyPendingOrderItems",
        {
            "order_id": PENDING,
            "item_ids": ["4274709903"],
            "new_item_ids": ["1793929609"],
            "payment_method_id": PAYPAL,
        },
    ),
    (
        rpc.BillingServiceStub,
        "ModifyPendingOrderPayment",  # same method again: τ² rejects it
        {"order_id": PENDING, "payment_method_id": PAYPAL},
    ),
    (
        rpc.OrderServiceStub,
        "ExchangeDeliveredOrderItems",
        {
            "order_id": DELIVERED,
            "item_ids": ["1646531091"],
            "new_item_ids": ["9580569596"],
            "payment_method_id": PAYPAL,
        },
    ),
    (
        rpc.BillingServiceStub,
        "ReturnDeliveredOrderItems",  # already exchange-requested: τ² rejects it
        {"order_id": DELIVERED, "item_ids": ["1646531091"], "payment_method_id": PAYPAL},
    ),
    (
        rpc.BillingServiceStub,
        "CancelPendingOrder",
        {"order_id": PENDING, "reason": "no longer needed"},
    ),
]


def _snake(name: str) -> str:
    return "".join(f"_{c.lower()}" if c.isupper() else c for c in name).lstrip("_")


def test_every_rpc_returns_exactly_what_tau2_returns(
    channel: grpc.Channel, base_db: RetailDB
) -> None:
    episode = start(channel)
    reference = get_environment(db=base_db, policy="")  # τ²'s own environment, same starting data
    assert {name for _, name, _ in CALLS} >= {
        m.name
        for s in pb.DESCRIPTOR.services_by_name.values()
        if s.name != "EpisodeService"
        for m in s.methods
    }
    errors = 0
    for stub_cls, name, fields in CALLS:
        request = getattr(pb, f"{name}Request")(episode_id=episode, **fields)
        expected = reference.get_response(
            ToolCall(id="x", name=_snake(name), arguments=tool_arguments(request))
        )
        try:
            got = getattr(stub_cls(channel), name)(request, timeout=T).result_json
        except grpc.RpcError as e:
            errors += 1
            assert expected.error, f"{name}: {e.details()}"
            assert dict(e.trailing_metadata())[TOOL_ERROR_KEY] == "true"
            got = f"Error: {e.details()}"
        assert got == expected.content, name
    assert errors >= 3  # the error cases above really failed, on both sides


def test_episodes_do_not_share_writes(channel: grpc.Channel) -> None:
    a, b = start(channel, "a"), start(channel, "b")
    billing = rpc.BillingServiceStub(channel)
    billing.CancelPendingOrder(
        pb.CancelPendingOrderRequest(episode_id=a, order_id=PENDING, reason="no longer needed"),
        timeout=T,
    )
    orders = rpc.OrderServiceStub(channel)
    get = pb.GetOrderDetailsRequest(order_id=PENDING)
    get.episode_id = a
    assert '"status": "cancelled"' in orders.GetOrderDetails(get, timeout=T).result_json
    get.episode_id = b
    assert '"status": "pending"' in orders.GetOrderDetails(get, timeout=T).result_json


def _error(call: Any) -> grpc.RpcError:
    with pytest.raises(grpc.RpcError) as info:
        call()
    return info.value


def test_infrastructure_errors_have_their_own_codes_and_no_tool_error_flag(
    channel: grpc.Channel,
) -> None:
    episodes = rpc.EpisodeServiceStub(channel)
    users = rpc.AccountServiceStub(channel)
    request = pb.GetUserDetailsRequest(episode_id="never-started", user_id=USER)

    cases = {
        grpc.StatusCode.INVALID_ARGUMENT: lambda: users.GetUserDetails(request),  # no deadline
        grpc.StatusCode.FAILED_PRECONDITION: lambda: users.GetUserDetails(request, timeout=T),
    }
    for code, call in cases.items():
        e = _error(call)
        assert e.code() == code, e.details()
        assert TOOL_ERROR_KEY not in dict(e.trailing_metadata() or ())

    assert (
        _error(lambda: episodes.StartEpisode(pb.StartEpisodeRequest(), timeout=T)).code()
        == grpc.StatusCode.INVALID_ARGUMENT
    )
    start(channel, "twice")
    e = _error(lambda: start(channel, "twice"))
    assert e.code() == grpc.StatusCode.ALREADY_EXISTS
    episodes.EndEpisode(pb.EndEpisodeRequest(episode_id="twice"), timeout=T)
    episodes.EndEpisode(pb.EndEpisodeRequest(episode_id="twice"), timeout=T)  # idempotent


def test_health_reports_serving(channel: grpc.Channel) -> None:
    check = health_pb2_grpc.HealthStub(channel).Check
    for service in ["", "opsdesk.v1.OrderService"]:
        reply = check(health_pb2.HealthCheckRequest(service=service), timeout=T)
        assert reply.status == health_pb2.HealthCheckResponse.SERVING


@pytest.mark.parametrize(
    ("message", "code"),
    [
        ("Order not found", grpc.StatusCode.NOT_FOUND),
        ("Number of 123 not found.", grpc.StatusCode.NOT_FOUND),
        ("New item 9 not found or available", grpc.StatusCode.NOT_FOUND),
        ("Invalid reason", grpc.StatusCode.INVALID_ARGUMENT),
        ("The number of items to be exchanged should match", grpc.StatusCode.INVALID_ARGUMENT),
        ("Payment method should be the original payment method", grpc.StatusCode.INVALID_ARGUMENT),
        ("Non-pending order cannot be cancelled", grpc.StatusCode.FAILED_PRECONDITION),
        (
            "Insufficient gift card balance to pay for the order",
            grpc.StatusCode.FAILED_PRECONDITION,
        ),
        ("User lookup is ambiguous", grpc.StatusCode.FAILED_PRECONDITION),
    ],
)
def test_status_for(message: str, code: grpc.StatusCode) -> None:
    assert status_for(message) == code
