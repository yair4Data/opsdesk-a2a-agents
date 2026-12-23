"""The domain gRPC service: τ² retail tools behind domain.proto (ADR 0005, ADR 0006).

Every RPC of Account/Order/BillingService maps to the τ² tool of the same name in
snake_case, with the same arguments; the drift test keeps the two in step. So the handlers
are built from the proto descriptors in one loop instead of 14 hand-written methods.
"""

import logging
import signal
from collections.abc import Callable
from concurrent import futures
from types import FrameType
from typing import Any

import grpc
from grpc_health.v1 import health, health_pb2, health_pb2_grpc
from grpc_reflection.v1alpha import reflection
from opsdesk.v1 import domain_pb2, domain_pb2_grpc
from pydantic_settings import BaseSettings, SettingsConfigDict

from domain_service.episodes import EpisodeExistsError, EpisodeStore, UnknownEpisodeError

log = logging.getLogger(__name__)

# Trailing metadata on a failed call whose error is τ²'s own tool error (bad order id,
# order not pending...). The MCP layer turns those back into "Error: <message>" for the
# agent; any other failure (no deadline, unknown episode) is an infrastructure error.
TOOL_ERROR_KEY = "opsdesk-tool-error"

_NO_DEADLINE_SECONDS = 24 * 3600

_TOOL_SERVICES = {
    "AccountService": domain_pb2_grpc.add_AccountServiceServicer_to_server,
    "OrderService": domain_pb2_grpc.add_OrderServiceServicer_to_server,
    "BillingService": domain_pb2_grpc.add_BillingServiceServicer_to_server,
}


class DomainServiceSettings(BaseSettings):
    """From the environment (DOMAIN_SERVICE_*); τ² itself reads TAU2_DATA_DIR."""

    model_config = SettingsConfigDict(env_prefix="DOMAIN_SERVICE_", env_ignore_empty=True)

    port: int = 50051
    max_workers: int = 16
    # Seconds in-flight calls get to finish on SIGTERM (Kubernetes waits 30 by default).
    grace_seconds: float = 10.0


def status_for(tool_error: str) -> grpc.StatusCode:
    """Map a τ² tool error message to a gRPC status code.

    τ² raises a bare ValueError for every failure, so the message is all there is.
    """
    text = tool_error.lower()
    if "not found" in text:
        return grpc.StatusCode.NOT_FOUND
    if text.startswith("invalid") or "should match" in text or "should be the original" in text:
        return grpc.StatusCode.INVALID_ARGUMENT
    # Non-pending / non-delivered order, insufficient gift card balance, ambiguous lookup:
    # a valid request the current state doesn't allow.
    return grpc.StatusCode.FAILED_PRECONDITION


def _check_call(episode_id: str, context: grpc.ServicerContext) -> None:
    remaining = context.time_remaining()
    # Without a deadline, grpcio reports ~9.2e18 s (an infinite deadline), not the None
    # its docs promise; no real tool call needs a day.
    if remaining is None or remaining > _NO_DEADLINE_SECONDS:
        context.abort(grpc.StatusCode.INVALID_ARGUMENT, "every call needs a deadline")
    if remaining <= 0:  # the client already gave up: don't start (or half-do) the work
        context.abort(grpc.StatusCode.DEADLINE_EXCEEDED, "deadline passed before the call ran")
    if not episode_id:
        context.abort(grpc.StatusCode.INVALID_ARGUMENT, "episode_id is required")


def tool_arguments(request: Any) -> dict[str, object]:
    """The τ² tool arguments of a request: every field but episode_id, Address flattened."""
    args: dict[str, object] = {}
    for field in request.DESCRIPTOR.fields:
        if field.name == "episode_id":
            continue
        value = getattr(request, field.name)
        if field.message_type is not None and field.message_type.name == "Address":
            args.update({f.name: getattr(value, f.name) for f in field.message_type.fields})
        elif field.is_repeated:
            args[field.name] = list(value)
        else:
            args[field.name] = value
    return args


def _snake(name: str) -> str:
    return "".join(f"_{c.lower()}" if c.isupper() else c for c in name).lstrip("_")


def _tool_handler(store: EpisodeStore, tool: str, response_cls: Any) -> Callable[..., Any]:
    def handle(self: object, request: Any, context: grpc.ServicerContext) -> Any:
        _check_call(request.episode_id, context)
        try:
            result = store.call(request.episode_id, tool, tool_arguments(request))
        except UnknownEpisodeError:
            context.abort(
                grpc.StatusCode.FAILED_PRECONDITION,
                f"episode {request.episode_id!r} not started (call StartEpisode first)",
            )
        if result.error:
            message = result.content.removeprefix("Error: ")
            context.set_trailing_metadata(((TOOL_ERROR_KEY, "true"),))
            context.abort(status_for(message), message)
        return response_cls(result_json=result.content)

    return handle


class EpisodeServicer(domain_pb2_grpc.EpisodeServiceServicer):
    def __init__(self, store: EpisodeStore) -> None:
        self._store = store

    def StartEpisode(
        self, request: domain_pb2.StartEpisodeRequest, context: grpc.ServicerContext
    ) -> domain_pb2.StartEpisodeResponse:
        _check_call(request.episode_id, context)
        try:
            self._store.start(request.episode_id)
        except EpisodeExistsError:
            context.abort(
                grpc.StatusCode.ALREADY_EXISTS, f"episode {request.episode_id!r} already started"
            )
        return domain_pb2.StartEpisodeResponse()

    def EndEpisode(
        self, request: domain_pb2.EndEpisodeRequest, context: grpc.ServicerContext
    ) -> domain_pb2.EndEpisodeResponse:
        _check_call(request.episode_id, context)
        self._store.end(request.episode_id)
        return domain_pb2.EndEpisodeResponse()


def build_server(
    store: EpisodeStore, settings: DomainServiceSettings
) -> tuple[grpc.Server, health.HealthServicer, int]:
    """A server with every domain service, health and reflection. Returns the bound port."""
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=settings.max_workers))
    services = domain_pb2.DESCRIPTOR.services_by_name

    domain_pb2_grpc.add_EpisodeServiceServicer_to_server(EpisodeServicer(store), server)
    for name, add_to_server in _TOOL_SERVICES.items():
        base = getattr(domain_pb2_grpc, f"{name}Servicer")
        handlers = {
            m.name: _tool_handler(store, _snake(m.name), getattr(domain_pb2, m.output_type.name))
            for m in services[name].methods
        }
        add_to_server(type(name, (base,), handlers)(), server)

    health_servicer = health.HealthServicer()
    health_pb2_grpc.add_HealthServicer_to_server(health_servicer, server)
    full_names = [s.full_name for s in services.values()]
    for service_name in ["", *full_names]:  # "" = the server as a whole
        health_servicer.set(service_name, health_pb2.HealthCheckResponse.SERVING)

    reflection.enable_server_reflection(
        [*full_names, health.SERVICE_NAME, reflection.SERVICE_NAME], server
    )
    port = server.add_insecure_port(f"[::]:{settings.port}")
    return server, health_servicer, port


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    from tau2.domains.retail.data_model import RetailDB
    from tau2.domains.retail.utils import RETAIL_DB_PATH

    settings = DomainServiceSettings()
    store = EpisodeStore(RetailDB.load(RETAIL_DB_PATH))
    server, health_servicer, port = build_server(store, settings)
    server.start()
    log.info("domain service listening on :%d", port)

    def stop(signum: int, frame: FrameType | None) -> None:
        # Report NOT_SERVING first, so readiness fails and no new calls are routed here,
        # then let in-flight calls finish.
        health_servicer.enter_graceful_shutdown()
        server.stop(settings.grace_seconds)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    server.wait_for_termination()
