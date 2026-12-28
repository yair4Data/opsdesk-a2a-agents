"""The kit with a fake backend and locally made token keys: no gRPC, Docker or Keycloak."""

import json
import time
from collections.abc import Mapping
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from mcp.shared.exceptions import MCPError
from mcp_server_kit import (
    EPISODE_ID_META,
    IDEMPOTENCY_KEY_META,
    REJECTED_META,
    AuditEvent,
    AuditHook,
    McpServerSettings,
    ToolOutcome,
    ToolSpec,
    build_app,
)
from mcp_server_kit.adapters.jwt_verifier import JwtVerifier
from mcp_server_kit.adapters.memory_idempotency import MemoryIdempotencyStore
from starlette.testclient import TestClient

VERSION = "2026-07-28"
ECHO = ToolSpec(
    name="echo",
    description="Echo.",
    write=False,
    scope="echo:read",
    input_schema={
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    },
)


PAY = ECHO.model_copy(update={"name": "pay", "write": True, "scope": "echo:write"})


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
    audit: AuditHook | None = None,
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
        verifier=None,
        idempotency=store or MemoryIdempotencyStore(),
        audit=audit,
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
        build_app("t", [PAY], FakeBackend(), McpServerSettings(), ready, "0", verifier=None)


# --- authentication ---

ISSUER = "http://auth.test/realms/t"
RESOURCE = "http://127.0.0.1:8000/mcp"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(key: Any = KEY, **claims: Any) -> str:
    body = {
        "iss": ISSUER,
        "aud": RESOURCE,
        "exp": int(time.time()) + 60,
        "azp": "agent",
        "scope": "echo:read",
        **claims,
    }
    body = {k: v for k, v in body.items() if v is not None}
    return jwt.encode(body, key, algorithm="RS256", headers={"kid": "k1"})


@pytest.fixture
def verifier(monkeypatch: pytest.MonkeyPatch) -> JwtVerifier:
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key(), as_dict=True)
    monkeypatch.setattr(
        jwt.PyJWKClient, "fetch_data", lambda self: {"keys": [{**jwk, "kid": "k1", "use": "sig"}]}
    )
    return JwtVerifier(ISSUER, "http://auth.test/certs", RESOURCE)


async def test_a_good_token_is_accepted(verifier: JwtVerifier) -> None:
    accepted = await verifier.verify_token(token())
    assert accepted is not None
    assert (accepted.client_id, accepted.scopes) == ("agent", ["echo:read"])


@pytest.mark.parametrize(
    "bad",
    [
        token(aud="http://other-server/mcp"),
        token(aud=None),
        token(iss="http://evil.test"),
        token(exp=int(time.time()) - 1),
        token(exp=None),
        token(key=OTHER_KEY),
        jwt.encode({"iss": ISSUER, "aud": RESOURCE}, "x" * 32, "HS256", headers={"kid": "k1"}),
        "not-a-jwt",
    ],
)
async def test_bad_tokens_are_refused(verifier: JwtVerifier, bad: str) -> None:
    assert await verifier.verify_token(bad) is None


def auth_call(http: TestClient, tool: str, bearer: str | None) -> Any:
    meta = {
        "io.modelcontextprotocol/protocolVersion": VERSION,
        "io.modelcontextprotocol/clientCapabilities": {},
        EPISODE_ID_META: "e1",
        "opsdesk.dev/idempotency-key": "k1",
    }
    headers = {
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": VERSION,
        "Mcp-Method": "tools/call",
        "Mcp-Name": tool,
    }
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    params = {"name": tool, "arguments": {"text": "hi"}, "_meta": meta}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}
    return http.post("/mcp", json=body, headers=headers)


def test_server_requires_a_token_and_the_tools_scope(verifier: JwtVerifier) -> None:
    backend, store = FakeBackend(), MemoryIdempotencyStore()

    async def ready() -> bool:
        return True

    settings, audit = McpServerSettings(issuer=ISSUER, resource_url=RESOURCE), FakeAudit()
    app = build_app(
        "t",
        [ECHO, PAY],
        backend,
        settings,
        ready,
        "0",
        verifier=verifier,
        idempotency=store,
        audit=audit,
    )
    with TestClient(app, base_url="http://127.0.0.1:8000") as http:
        metadata = http.get("/.well-known/oauth-protected-resource/mcp").json()
        assert metadata["resource"] == RESOURCE
        assert metadata["authorization_servers"] == [ISSUER]
        assert metadata["scopes_supported"] == ["echo:read", "echo:write"]

        anonymous = auth_call(http, "echo", None)
        assert anonymous.status_code == 401
        assert "resource_metadata=" in anonymous.headers["www-authenticate"]
        assert auth_call(http, "echo", token(aud="http://other/mcp")).status_code == 401

        assert auth_call(http, "echo", token()).json()["result"]["content"][0]["text"] == "hi"
        refused = auth_call(http, "pay", token()).json()
        assert "needs echo:write" in refused["error"]["message"]
        assert [c[0] for c in backend.calls] == ["echo"]
        # The refusal claimed nothing: the same key still works once the scope is there.
        assert "result" in auth_call(http, "pay", token(scope="echo:write")).json()
        assert http.get("/healthz").status_code == 200  # probes need no token
    assert [(e.client_id, e.outcome) for e in audit.events] == [
        ("agent", "ok"),
        ("agent", "denied"),
        ("agent", "ok"),
    ]


def test_authentication_without_its_settings_is_refused(verifier: JwtVerifier) -> None:
    async def ready() -> bool:
        return True

    with pytest.raises(ValueError, match="issuer"):
        build_app("t", [ECHO], FakeBackend(), McpServerSettings(), ready, "0", verifier=verifier)


class FakeAudit:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []

    async def record(self, event: AuditEvent) -> None:
        self.events.append(event)


def test_every_call_to_a_known_tool_is_audited_however_it_ends() -> None:
    audit = FakeAudit()

    class Backend(FakeBackend):
        async def call(
            self, tool: str, arguments: Mapping[str, Any], episode_id: str
        ) -> ToolOutcome:
            if arguments["text"] == "no":
                return ToolOutcome(text="Error: no", is_error=True)
            if arguments["text"] == "down":
                raise MCPError(-32603, "backend UNAVAILABLE")
            return ToolOutcome(text="fine")

    with client(Backend(), audit=audit) as http:
        call(http, {"text": "secret"})
        call(http, {"text": "no"})
        call(http, {"text": "down"})
        rejected = call(http, {"text": 1})["result"]
        call(http, {"text": "x"}, **{EPISODE_ID_META: "\ud800"})
        call(http, {"text": "x"}, name="nope")  # not a tool: nothing to audit

    assert [e.outcome for e in audit.events] == [
        "ok",
        "tool_error",
        "failed",
        "rejected",
        "rejected",
    ]
    assert rejected["_meta"][REJECTED_META] is True
    assert "secret" not in audit.events[0].model_dump_json()
    assert audit.events[0].episode_id == "ep1"
