"""A whole MCP server in front of a gRPC service: an app adds tool definitions and settings.

Wires the kit's adapters together: gRPC backend, JWT verifier, Postgres idempotency keys,
audit events to the log, and readiness from the gRPC health service.
"""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import grpc
from google.protobuf.descriptor import ServiceDescriptor
from grpc_health.v1 import health_pb2, health_pb2_grpc
from mcp.server.auth.provider import TokenVerifier
from starlette.applications import Starlette

from mcp_server_kit.adapters.grpc_backend import GrpcToolBackend
from mcp_server_kit.adapters.jwt_verifier import JwtVerifier
from mcp_server_kit.adapters.log_audit import LogAuditHook
from mcp_server_kit.adapters.postgres_idempotency import PostgresIdempotencyStore
from mcp_server_kit.idempotency import IdempotencyStore
from mcp_server_kit.server import McpServerSettings, build_app, load_tools, serve


class GrpcMcpSettings(McpServerSettings):
    domain_target: str = "localhost:50051"
    deadline_seconds: float = 5.0


@dataclass(frozen=True)
class GrpcMcpServer:
    name: str
    version: str
    services: Sequence[ServiceDescriptor]
    tools_file: Path

    def create_app(
        self,
        settings: GrpcMcpSettings,
        idempotency: IdempotencyStore,
        verifier: TokenVerifier | None,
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

        return build_app(
            self.name,
            load_tools(self.tools_file),
            GrpcToolBackend(channel, self.services, settings.deadline_seconds),
            settings,
            ready,
            self.version,
            verifier=verifier,
            idempotency=idempotency,
            audit=LogAuditHook(),
        )

    async def run(self, settings: GrpcMcpSettings) -> None:
        prefix = settings.model_config.get("env_prefix", "")
        if settings.database_url is None:
            raise SystemExit("DATABASE_URL is required: write tools store idempotency keys there")
        if settings.issuer is None or settings.jwks_url is None or settings.resource_url is None:
            raise SystemExit(f"{prefix}ISSUER and {prefix}JWKS_URL are required")
        verifier = JwtVerifier(settings.issuer, settings.jwks_url, settings.resource_url)
        store = PostgresIdempotencyStore(settings.database_url.get_secret_value())
        await store.create_schema()
        await serve(self.create_app(settings, store, verifier), settings)

    def main(self, settings: GrpcMcpSettings) -> None:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
        asyncio.run(self.run(settings))
