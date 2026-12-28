# MCP and OAuth

## In one sentence

MCP is a standard way for an agent to list and call tools over HTTP; OAuth decides which agent
may call which tool, using signed tokens each server checks by itself.

## How it works

**MCP.** JSON-RPC messages over one HTTP endpoint. `tools/list` returns names, descriptions and
JSON Schemas; `tools/call` runs one. Since spec 2026-07-28 there is no handshake and no session:
every request carries what the server needs, partly in `params._meta`.

**From token to tool result.**

```
agent -> MCP server      no token: 401 + where its metadata is
agent -> Keycloak        client id + secret (client credentials)
agent <- Keycloak        JWT: iss, aud = this server, scope, exp; signed
agent -> MCP server      Bearer JWT
MCP server               signature (cached public keys), iss, aud, exp   else 401
                         does the token hold this tool's scope?         else refused
                         arguments fit the schema?                      else "Error: ..."
                         write: claim the idempotency key in Postgres
MCP server -> domain     gRPC with a deadline
```

**A write whose reply is lost.** The agent runtime makes one key per intended write and sends the
same key on every retry. The server claims the key (an atomic insert) before it runs the write and
stores the outcome after. A retry finds the stored outcome. If the claim has no outcome, nobody
knows whether the write happened, so it is not run again.

**What the model never sees:** the episode id, the idempotency key and the token. The runtime adds
them, so a prompt can't talk the model into changing them.

## What surprised me / what I got wrong at first

- **Keycloak doesn't put your server in `aud`.** It takes an audience mapper per scope.
- **The issuer is compared as an exact string.** Pods reach Keycloak at a different address than
  the host does, but tokens must name one issuer.
- **Two kinds of error again.** `isError: true` is text for the model. A JSON-RPC error is for
  the runtime. Mixing them makes the model apologize to a customer for a network failure.
- **At most once, not exactly once.** A key can't tell you whether an interrupted write happened.
- **The MCP client wraps errors.** It runs task groups, so an exception raised while it is open
  comes out as an `ExceptionGroup`. Our session holds the error until the client has closed.
- **Reads need checking too.** τ²'s replay compares writes only, so a wrong read would have gone
  unnoticed. Platform mode compares every answer.

## Trade-offs and alternatives

- **Checking JWTs locally vs asking Keycloak each time.** Local is fast and survives a Keycloak
  outage, but a revoked client works until its token expires (5 minutes).
- **One scope per tool vs per server.** Per tool lets the account agent read orders without being
  able to change them.
- **Key from the caller vs a hash of the arguments.** A hash needs no cooperation, but blocks a
  second identical write that was intended.
- **Shared kit vs two servers.** Everything both servers need is in `mcp-server-kit`; each app is
  its tool definitions and settings.

## How it shows up in this repo

- [`mcp_server_kit/server.py`](../../packages/mcp-server-kit/src/mcp_server_kit/server.py): scope,
  arguments, audit event, result.
- [`idempotency.py`](../../packages/mcp-server-kit/src/mcp_server_kit/idempotency.py) and
  [`jwt_verifier.py`](../../packages/mcp-server-kit/src/mcp_server_kit/adapters/jwt_verifier.py).
- [`platform_tools.py`](../../apps/orchestrator/src/orchestrator/platform_tools.py): the client:
  token, keys, retries.
- [MCP servers](../components/mcp-servers.md), [ADR 0007](../adr/0007-mcp-servers.md),
  [ADR 0008](../adr/0008-idempotency-keys.md), [ADR 0009](../adr/0009-mcp-authorization.md),
  [ADR 0011](../adr/0011-platform-mode.md), [primer §2–3](primers/02-phase-2.md).

## Interview questions I can now answer

- **Walk through the OAuth flow.** The diagram above: client credentials to Keycloak, JWT back,
  bearer token to the MCP server, which checks signature, issuer, audience and expiry, then the
  tool's scope.
- **Why check the audience?** Otherwise a token issued for the orders server also works at the
  billing server, and any server you call could replay your token elsewhere.
- **Why can a stateless MCP server sit behind plain round-robin?** Nothing about a client is in a
  replica's memory. The episode is in the domain service, the keys are in Postgres, and the
  request names both.
- **A refund call times out. Did it happen?** Unknown. Retry with the same key: either the stored
  result comes back, or the write runs for the first time, or the server says the outcome is
  unknown and the agent has to read the order first.
- **What can a prompt injection do here?** Make the agent misuse tools it already has. It can't
  widen the token's scopes.
