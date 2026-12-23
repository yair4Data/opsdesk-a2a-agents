"""Wiring: which domain services this server exposes. The rest is mcp-server-kit."""

import asyncio
from importlib.metadata import version
from pathlib import Path

import grpc
from grpc_health.v1 import health_pb2, health_pb2_grpc
from mcp.server.auth.provider import TokenVerifier
from mcp_server_kit import IdempotencyStore, McpServerSettings, build_app, load_tools, serve
from mcp_server_kit.adapters.grpc_backend import GrpcToolBackend
from mcp_server_kit.adapters.jwt_verifier import JwtVerifier
from mcp_server_kit.adapters.postgres_idempotency import PostgresIdempotencyStore
from opsdesk.v1 import domain_pb2
from pydantic_settings import SettingsConfigDict
from starlette.applications import Starlette

SERVICES = [domain_pb2.DESCRIPTOR.services_by_name[n] for n in ("AccountService", "OrderService")]
TOOLS_FILE = Path(__file__).with_name("tools.json")


class Settings(McpServerSettings):
    """From the environment (MCP_ORDERS_*)."""

    model_config = SettingsConfigDict(env_prefix="MCP_ORDERS_", env_ignore_empty=True)

    port: int = 8001
    resource_url: str | None = "http://localhost:8001/mcp"
    domain_target: str = "localhost:50051"
    deadline_seconds: float = 5.0


def create_app(
    settings: Settings, idempotency: IdempotencyStore, verifier: TokenVerifier | None
) -> Starlette:
    """Call inside the event loop that will serve: a grpc.aio channel belongs to one loop."""
    channel = grpc.aio.insecure_channel(settings.domain_target)
    check = health_pb2_grpc.HealthStub(channel).Check

    async def ready() -> bool:
        try:
            reply = await check(health_pb2.HealthCheckRequest(), timeout=1.0)
        except grpc.aio.AioRpcError:
            return False
        return bool(reply.status == health_pb2.HealthCheckResponse.SERVING)

    backend = GrpcToolBackend(channel, SERVICES, settings.deadline_seconds)
    return build_app(
        "opsdesk-orders",
        load_tools(TOOLS_FILE),
        backend,
        settings,
        ready,
        version("mcp-orders"),
        verifier=verifier,
        idempotency=idempotency,
    )


async def run(settings: Settings) -> None:
    if settings.database_url is None:
        raise SystemExit("DATABASE_URL is required: write tools store idempotency keys there")
    if settings.issuer is None or settings.jwks_url is None or settings.resource_url is None:
        raise SystemExit("MCP_ORDERS_ISSUER and MCP_ORDERS_JWKS_URL are required")
    verifier = JwtVerifier(settings.issuer, settings.jwks_url, settings.resource_url)
    store = PostgresIdempotencyStore(settings.database_url.get_secret_value())
    await store.create_schema()
    await serve(create_app(settings, store, verifier), settings)


def main() -> None:
    asyncio.run(run(Settings()))
