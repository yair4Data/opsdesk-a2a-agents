"""The kit with a fake backend: no gRPC, no Docker."""

import json
from collections.abc import Mapping
from typing import Any

import pytest
from mcp.shared.exceptions import MCPError
from mcp_server_kit import (
    EPISODE_ID_META,
    IDEMPOTENCY_KEY_META,
    McpServerSettings,
    ToolOutcome,
    ToolSpec,
    build_app,
)
from mcp_server_kit.adapters.memory_idempotency import MemoryIdempotencyStore
from starlette.testclient import TestClient

VERSION = "2026-07-28"
ECHO = ToolSpec(
    name="echo",
    description="Echo.",
    write=False,
    input_schema={
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    },
)


PAY = ECHO.model_copy(update={"name": "pay", "write": True})


class FakeBackend:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any], str]] = []

    async def call(self, tool: str, arguments: Mapping[str, Any], episode_id: str) -> ToolOutcome:
        self.calls.append((tool, dict(arguments), episode_id))
        return ToolOutcome(text=str(arguments["text"]))


def client(
    backend: FakeBackend,
    is_ready: bool = True,
    store: MemoryIdempotencyStore | None = None,
) -> TestClient:
    async def ready() -> bool:
        return is_ready

    app = build_app(
        "t",
        [ECHO, PAY],
        backend,
        McpServerSettings(),
        ready,
        "0",
        idempotency=store or MemoryIdempotencyStore(),
    )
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
        assert [t["name"] for t in post(a, "tools/list", {})["result"]["tools"]] == ["echo", "pay"]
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


def pay(http: TestClient, key: str, text: str = "10", episode: str = "ep1") -> Any:
    meta = {EPISODE_ID_META: episode, IDEMPOTENCY_KEY_META: key}
    return call(http, {"text": text}, name="pay", **meta)


def test_a_retried_write_runs_once_on_any_replica() -> None:
    backend, store = FakeBackend(), MemoryIdempotencyStore()
    with client(backend, store=store) as a, client(backend, store=store) as b:
        first = pay(a, "k1")["result"]
        assert pay(b, "k1")["result"] == first
        assert len(backend.calls) == 1
        assert pay(a, "k1", text="99")["error"]["code"] == -32602  # same key, other call
        pay(a, "k2")  # a new key is a new write
        pay(a, "k1", episode="ep2")  # keys are per episode
    assert len(backend.calls) == 3


def test_a_write_without_a_valid_key_never_runs() -> None:
    backend = FakeBackend()
    with client(backend) as http:
        assert "error" in call(http, {"text": "10"}, name="pay")
        for key in ["", "a\x00b", "k" * 201]:
            assert "error" in pay(http, key), key
    assert backend.calls == []


class FailingBackend(FakeBackend):
    async def call(self, tool: str, arguments: Mapping[str, Any], episode_id: str) -> ToolOutcome:
        await super().call(tool, arguments, episode_id)
        raise MCPError(-32603, "backend DEADLINE_EXCEEDED")


def test_a_write_with_an_unknown_outcome_is_not_run_again() -> None:
    backend = FailingBackend()
    with client(backend) as http:
        assert "DEADLINE_EXCEEDED" in pay(http, "k1")["error"]["message"]
        assert "no recorded result" in pay(http, "k1")["error"]["message"]
    assert len(backend.calls) == 1


def test_write_tools_need_a_store() -> None:
    async def ready() -> bool:
        return True

    with pytest.raises(ValueError, match="IdempotencyStore"):
        build_app("t", [PAY], FakeBackend(), McpServerSettings(), ready, "0")
