"""Which domain services this server exposes, and its settings. The rest is mcp-server-kit."""

from importlib.metadata import version
from pathlib import Path

from mcp_server_kit.adapters.grpc_server import GrpcMcpServer, GrpcMcpSettings
from opsdesk.v1 import domain_pb2
from pydantic_settings import SettingsConfigDict

SERVER = GrpcMcpServer(
    name="opsdesk-billing",
    version=version("mcp-billing"),
    services=[domain_pb2.DESCRIPTOR.services_by_name[n] for n in ("BillingService",)],
    tools_file=Path(__file__).with_name("tools.json"),
)


class Settings(GrpcMcpSettings):
    """From the environment (MCP_BILLING_*)."""

    model_config = SettingsConfigDict(env_prefix="MCP_BILLING_", env_ignore_empty=True)

    port: int = 8002
    resource_url: str | None = "http://localhost:8002/mcp"


def main() -> None:
    SERVER.main(Settings())
