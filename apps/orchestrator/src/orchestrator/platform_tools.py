"""Platform mode's tools (ADR 0011): an episode's calls go to the MCP servers.

    τ² worker thread -> PlatformTools session -> MCP (OAuth token) -> gRPC domain service

τ² is blocking code and the MCP client is async, so each episode gets its own event loop in
a background thread (anyio's blocking portal), and `call` hands one coroutine to it.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator, Iterator, Mapping
from contextlib import AsyncExitStack, asynccontextmanager, contextmanager
from typing import Any

import grpc
import httpx2
from anyio.from_thread import BlockingPortal, start_blocking_portal
from mcp.client import Client
from mcp.client.oauth import ClientCredentialsAuth
from mcp.shared.exceptions import ConnectionClosedError, RequestTimeoutError
from mcp_server_kit import EPISODE_ID_META, IDEMPOTENCY_KEY_META, REJECTED_META
from opsdesk.v1 import domain_pb2, domain_pb2_grpc
from opsdesk_contracts.tools import ToolReply
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from resilience import Deadline, RetryPolicy, retry

log = logging.getLogger(__name__)


class PlatformSettings(BaseSettings):
    """From PLATFORM_* in the environment or `.env`; the defaults are `make up`'s addresses."""

    model_config = SettingsConfigDict(
        env_prefix="PLATFORM_", env_file=".env", env_ignore_empty=True, extra="ignore"
    )

    mcp_urls: list[str] = ["http://localhost:8001/mcp", "http://localhost:8002/mcp"]
    domain_target: str = "localhost:50051"
    issuer: str = "http://localhost:8080/realms/opsdesk"
    # The single agent holds every scope. Phase 3's specialists get their own clients.
    client_id: str = "agent-orchestrator"
    client_secret: SecretStr | None = Field(
        None, validation_alias="AGENT_ORCHESTRATOR_CLIENT_SECRET"
    )
    # Longer than the MCP servers' own 5 s backend deadline, so their answer arrives first.
    attempt_timeout_s: float = 10.0
    deadline_s: float = 30.0  # one tool call, retries included


def _lost_reply(error: Exception) -> bool:
    """No answer came back. An answered error is final: the server knows better than we do."""
    if isinstance(error, grpc.aio.AioRpcError):
        return error.code() is grpc.StatusCode.UNAVAILABLE
    return isinstance(error, ConnectionClosedError | RequestTimeoutError)


class PlatformTools:
    """A `ToolPlatform` on the deployed services."""

    def __init__(self, settings: PlatformSettings) -> None:
        self._settings = settings
        self._policy = RetryPolicy(attempt_timeout=settings.attempt_timeout_s)

    @contextmanager
    def episode(self, episode_id: str) -> Iterator[_Session]:
        with (
            start_blocking_portal() as portal,
            portal.wrap_async_context_manager(self._open(episode_id)) as owners,
        ):
            session = _Session(portal, owners, episode_id, self._policy, self._settings.deadline_s)
            # Held until the clients are closed: their task groups would wrap it in an
            # ExceptionGroup, and the eval store would record that instead of the cause.
            error: Exception | None = None
            try:
                yield session
            except Exception as e:
                error = e
        if error is not None:
            raise error

    @asynccontextmanager
    async def _open(self, episode_id: str) -> AsyncIterator[dict[str, Client]]:
        """Start the episode and connect; yields each tool's MCP client."""
        async with grpc.aio.insecure_channel(self._settings.domain_target) as channel:
            episodes = domain_pb2_grpc.EpisodeServiceStub(channel)
            await self._start(episodes, episode_id)
            try:
                async with AsyncExitStack() as stack:
                    owners: dict[str, Client] = {}
                    for url in self._settings.mcp_urls:
                        client = await stack.enter_async_context(self._client(url))
                        for tool in (await client.list_tools()).tools:
                            owners[tool.name] = client
                    yield owners
            finally:
                try:
                    await episodes.EndEpisode(
                        domain_pb2.EndEpisodeRequest(episode_id=episode_id), timeout=5
                    )
                except grpc.aio.AioRpcError as e:  # it must not replace the episode's own error
                    log.warning("episode %s not ended: %s", episode_id, e.code().name)

    async def _start(self, episodes: Any, episode_id: str) -> None:
        async def start(timeout: float) -> None:
            await episodes.StartEpisode(
                domain_pb2.StartEpisodeRequest(episode_id=episode_id), timeout=timeout
            )

        await retry(
            start,
            policy=self._policy,
            deadline=Deadline.after(self._settings.deadline_s),
            retry_on=_lost_reply,
        )

    def _client(self, url: str) -> Client:
        s = self._settings
        auth: httpx2.Auth | None = None
        if s.client_secret is not None:
            # Fetches a token on the first request and a new one when it expires.
            auth = ClientCredentialsAuth(
                url,
                issuer=s.issuer,
                client_id=s.client_id,
                client_secret=s.client_secret.get_secret_value(),
                scopes=[],  # the client's default scopes, set in the realm
            )
        return Client(
            url,
            auth=auth,
            read_timeout_seconds=s.attempt_timeout_s,
            keep_open_on_network_error=True,  # else one lost reply ends the whole episode
        )


class _Session:
    """A `ToolSession`: blocking calls, run on the episode's event loop."""

    def __init__(
        self,
        portal: BlockingPortal,
        owners: dict[str, Client],
        episode_id: str,
        policy: RetryPolicy,
        deadline_s: float,
    ) -> None:
        self._portal = portal
        self._owners = owners
        self._episode_id = episode_id
        self._policy = policy
        self._deadline_s = deadline_s

    @property
    def tool_names(self) -> frozenset[str]:
        return frozenset(self._owners)

    def call(self, name: str, arguments: Mapping[str, Any]) -> ToolReply:
        return self._portal.call(self._call, name, dict(arguments))

    async def _call(self, name: str, arguments: dict[str, Any]) -> ToolReply:
        # One key per call the model made, shared by its retries. Reads ignore it.
        meta: Any = {EPISODE_ID_META: self._episode_id, IDEMPOTENCY_KEY_META: uuid.uuid4().hex}
        client = self._owners[name]
        result = await retry(
            lambda timeout: client.call_tool(
                name, arguments, read_timeout_seconds=timeout, meta=meta
            ),
            policy=self._policy,
            deadline=Deadline.after(self._deadline_s),
            retry_on=_lost_reply,
        )
        return ToolReply(
            text="".join(c.text for c in result.content if c.type == "text"),
            is_error=bool(result.is_error),
            rejected=bool((result.meta or {}).get(REJECTED_META)),
        )
