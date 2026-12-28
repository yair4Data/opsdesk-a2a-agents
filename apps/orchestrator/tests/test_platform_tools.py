"""PlatformTools against the real services, in this process: no cluster, Docker or tokens."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from agent_evals.adapters.tau2_source import route_tools
from domain_service.episodes import EpisodeStore
from domain_service.server import DomainServiceSettings, build_server
from mcp.client import Client
from mcp.shared.exceptions import ConnectionClosedError, MCPError
from mcp_billing import server as billing
from mcp_orders import server as orders
from mcp_server_kit.adapters.memory_idempotency import MemoryIdempotencyStore
from orchestrator.platform_tools import PlatformSettings, PlatformTools
from tau2.data_model.message import ToolCall
from tau2.domains.retail.data_model import RetailDB
from tau2.domains.retail.environment import get_environment

FIXTURE = Path(__file__).parents[2] / "domain_service/tests/fixtures/retail_db_small.json"
PENDING = "#W8770097"
CANCEL = {"order_id": PENDING, "reason": "no longer needed"}


@pytest.fixture(scope="module")
def base_db() -> RetailDB:
    return RetailDB.load(str(FIXTURE))


@pytest.fixture
def episodes(base_db: RetailDB) -> EpisodeStore:
    return EpisodeStore(base_db)


@pytest.fixture
def platform(episodes: EpisodeStore) -> Iterator[PlatformTools]:
    domain, _, port = build_server(episodes, DomainServiceSettings(port=0))
    domain.start()
    target = f"localhost:{port}"
    servers: list[uvicorn.Server] = []

    async def serve() -> None:
        store = MemoryIdempotencyStore()
        for app in (
            orders.SERVER.create_app(orders.Settings(domain_target=target), store, None),
            billing.SERVER.create_app(billing.Settings(domain_target=target), store, None),
        ):
            servers.append(uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning")))
        await asyncio.gather(*(s.serve() for s in servers))

    thread = threading.Thread(target=asyncio.run, args=(serve(),))
    thread.start()
    limit = time.monotonic() + 10
    while len(servers) < 2 or not all(s.started for s in servers):
        assert time.monotonic() < limit, "MCP servers did not start"
        time.sleep(0.01)
    ports = [s.servers[0].sockets[0].getsockname()[1] for s in servers]
    yield PlatformTools(
        PlatformSettings(
            _env_file=None,
            AGENT_ORCHESTRATOR_CLIENT_SECRET=None,
            mcp_urls=[f"http://127.0.0.1:{p}/mcp" for p in ports],
            domain_target=target,
        )
    )
    for s in servers:
        s.should_exit = True
    thread.join()
    domain.stop(None)


def test_an_episode_runs_on_the_platform_in_step_with_tau2(
    platform: PlatformTools, episodes: EpisodeStore, base_db: RetailDB
) -> None:
    env = get_environment(db=base_db, policy="")
    with platform.episode("e1") as session:
        assert len(session.tool_names) == 14
        route_tools(env, session)

        def ask(name: str, **arguments: Any) -> Any:
            return env.get_response(ToolCall(id="c", name=name, arguments=arguments))

        assert not ask("get_order_details", order_id=PENDING).error  # orders server
        assert not ask("cancel_pending_order", **CANCEL).error  # billing server
        assert ask("cancel_pending_order", **CANCEL).error  # τ²'s own refusal, same text
        assert '"cancelled"' in ask("get_order_details", order_id=PENDING).content
        assert ask("get_order_details", order="x").execution_status == "rejected"
        assert ask("calculate", expression="2 + 2").content == "4.0"
    assert episodes._envs == {}


def test_a_write_whose_reply_is_lost_is_retried_and_applied_once(
    platform: PlatformTools, episodes: EpisodeStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_call, real_tool = Client.call_tool, episodes.call
    sent, ran = [], []

    async def lossy(self: Client, name: str, *args: Any, **kwargs: Any) -> Any:
        sent.append(name)
        result = await real_call(self, name, *args, **kwargs)
        if len(sent) == 1:
            raise ConnectionClosedError(-32000, "reply lost")
        return result

    def count(episode_id: str, tool: str, arguments: dict[str, object]) -> Any:
        ran.append(tool)
        return real_tool(episode_id, tool, arguments)

    monkeypatch.setattr(Client, "call_tool", lossy)
    monkeypatch.setattr(episodes, "call", count)
    with platform.episode("e1") as session:
        reply = session.call("cancel_pending_order", CANCEL)
    assert not reply.is_error  # run twice, τ² would say "Non-pending order"
    assert (len(sent), len(ran)) == (2, 1)


def test_a_platform_failure_reaches_the_caller_as_itself(
    platform: PlatformTools, episodes: EpisodeStore
) -> None:
    with pytest.raises(MCPError, match="not started"), platform.episode("e1") as session:
        episodes.end("e1")
        session.call("get_order_details", {"order_id": PENDING})


def test_the_episodes_own_error_is_not_wrapped(platform: PlatformTools) -> None:
    with pytest.raises(KeyError, match="agent"), platform.episode("e1"):
        raise KeyError("agent")
