"""The kit with a fake backend: no gRPC, no Docker."""

import json
from collections.abc import Mapping
from typing import Any

from mcp_server_kit import (
    EPISODE_ID_META,
    McpServerSettings,
    ToolOutcome,
    ToolSpec,
    build_app,
)
from starlette.testclient import TestClient

VERSION = "2026-07-28"
ECHO = ToolSpec(
    name="echo",
    description="Echo.",
    input_schema={
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    },
)


class FakeBackend:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any], str]] = []

    async def call(self, tool: str, arguments: Mapping[str, Any], episode_id: str) -> ToolOutcome:
        self.calls.append((tool, dict(arguments), episode_id))
        return ToolOutcome(text=str(arguments["text"]))


def client(backend: FakeBackend, is_ready: bool = True) -> TestClient:
    async def ready() -> bool:
        return is_ready

    app = build_app("t", [ECHO], backend, McpServerSettings(), ready, "0")
    return TestClient(app, base_url="http://127.0.0.1:8000")


def post(http: TestClient, method: str, params: dict[str, Any]) -> Any:
    """One raw JSON-RPC request, as a 2026-07-28 client sends it: no handshake, no session."""
    meta = {
        "io.modelcontextprotocol/protocolVersion": VERSION,
        "io.modelcontextprotocol/clientCapabilities": {},
        **params.pop("_meta", {}),
    }
    headers = {
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": VERSION,
        "Mcp-Method": method,
    }
    if "name" in params:
        headers["Mcp-Name"] = params["name"]
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": {**params, "_meta": meta}}
    # Dumped here, ASCII-escaped, so a test can send text that isn't valid UTF-8.
    headers["Content-Type"] = "application/json"
    response = http.post("/mcp", content=json.dumps(body), headers=headers)
    assert "mcp-session-id" not in response.headers
    return response.json()


def call(http: TestClient, arguments: dict[str, Any], name: str = "echo", **meta: str) -> Any:
    meta = meta or {EPISODE_ID_META: "ep1"}
    return post(http, "tools/call", {"name": name, "arguments": arguments, "_meta": meta})


def test_any_replica_serves_any_request() -> None:
    first, second = FakeBackend(), FakeBackend()
    with client(first) as a, client(second) as b:
        assert [t["name"] for t in post(a, "tools/list", {})["result"]["tools"]] == ["echo"]
        result = call(b, {"text": "hi"})["result"]  # b never saw a request before
    assert result["content"][0]["text"] == "hi"
    assert not result["isError"]
    assert second.calls == [("echo", {"text": "hi"}, "ep1")]


def test_bad_calls_never_reach_the_backend() -> None:
    backend = FakeBackend()
    with client(backend) as http:
        for arguments in [{}, {"text": 1}, {"text": "x", "extra": 1}]:
            assert call(http, arguments)["result"]["isError"], arguments
        assert "error" in call(http, {"text": "x"}, name="nope")
        assert "error" in call(http, {"text": "x"}, other="no-episode")
        bad_id = call(http, {"text": "x"}, **{EPISODE_ID_META: "\ud800"})
        assert bad_id["error"]["code"] == -32602  # INVALID_PARAMS
    assert backend.calls == []


def test_health() -> None:
    with client(FakeBackend(), is_ready=False) as http:
        assert http.get("/healthz").status_code == 200
        assert http.get("/readyz").status_code == 503
