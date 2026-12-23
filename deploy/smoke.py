"""`make smoke`: one real call through the running platform, as an agent makes it.

Token from Keycloak -> start an episode (gRPC) -> call a tool over MCP -> end the episode.
"""

import asyncio
import os
import uuid

import grpc
import httpx2
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client
from mcp_server_kit import EPISODE_ID_META
from opsdesk.v1 import domain_pb2, domain_pb2_grpc

TOKEN_URL = "http://localhost:8080/realms/opsdesk/protocol/openid-connect/token"
MCP_URL = "http://localhost:8001/mcp"


async def main() -> None:
    async with httpx2.AsyncClient() as http:
        reply = await http.post(
            TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": "agent-order",
                "client_secret": os.environ["AGENT_ORDER_CLIENT_SECRET"],
            },
        )
        reply.raise_for_status()
        token = reply.json()["access_token"]
        anonymous = await http.post(MCP_URL, json={})
        assert anonymous.status_code == 401, f"no token got {anonymous.status_code}"

    episode = f"smoke-{uuid.uuid4().hex}"
    async with grpc.aio.insecure_channel("localhost:50051") as channel:
        episodes = domain_pb2_grpc.EpisodeServiceStub(channel)
        await episodes.StartEpisode(domain_pb2.StartEpisodeRequest(episode_id=episode), timeout=10)
        try:
            async with (
                httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as authed,
                Client(streamable_http_client(MCP_URL, http_client=authed)) as mcp,
            ):
                got = await mcp.call_tool(
                    "list_all_product_types", {}, meta={EPISODE_ID_META: episode}
                )
                assert not got.is_error, got.content
        finally:
            await episodes.EndEpisode(domain_pb2.EndEpisodeRequest(episode_id=episode), timeout=10)
    print("ok: token, 401 without one, episode, tool call")


asyncio.run(main())
