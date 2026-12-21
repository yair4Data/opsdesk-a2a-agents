# Phase 2 primer: gRPC, MCP, OAuth for MCP, Kubernetes basics

Read this before building phase 2, then the official pages linked in each section. It covers
the phase's four "Learn first" topics. MCP facts are as of spec revision **2026-07-28**
(the latest in December 2026; the one before was 2025-11-25). Check the spec if you read
this much later.

---

## 1. Protobuf and gRPC

### Messages: a schema whose identity is numbers

A `.proto` file defines typed messages:

```proto
message GetOrderDetailsRequest {
  string episode_id = 1;
  string order_id = 2;
}
```

On the wire a field is encoded as **(field number, wire type, value)**. The name
`order_id` never travels; it exists only in generated code. This one fact drives every
compatibility rule:

| Change | Old clients | Why |
|---|---|---|
| Rename a field | Fine on the wire | Same number. Only source code that used the old name breaks. |
| Add a field (new number) | Fine | Old readers skip unknown numbers; new readers see the default for old messages. |
| Change a field's number | **Broken, silently** | Old clients write to number 2, the new server reads number 2 as something else, or nothing. |
| Change a field's type | **Broken** | Same number, bytes decoded as the wrong type. |
| Delete a field | Fine, if you `reserved` the number | Otherwise someone later reuses the number with another meaning. |

> [!IMPORTANT]
> **proto3 scalars have no "missing".** An unset `string` reads as `""` and an unset number
> as `0`, so the server can't tell "not sent" from "sent empty". Validate required fields
> yourself. (`optional` restores presence tracking for a scalar when you need it.)

### Services and the four call shapes

```proto
service OrderService {
  rpc GetOrderDetails(GetOrderDetailsRequest) returns (GetOrderDetailsResponse);
}
```

gRPC runs over HTTP/2. A method is one of: **unary** (one request, one response),
**server streaming**, **client streaming**, or **bidirectional streaming**. Tool calls are
unary. From the proto, a code generator writes a **stub** (the client class) and a
**servicer** base class (the server implements it).

### Deadlines

A **deadline** is an absolute point in time by which the client needs an answer; the client
sets it per call (`stub.GetOrderDetails(req, timeout=2.0)` in Python). It travels to the
server as the `grpc-timeout` header, so the server can see how long it has left
(`context.time_remaining()`) and should stop work the client has given up on. When it
passes, the client gets `DEADLINE_EXCEEDED`.

> [!WARNING]
> **gRPC's default deadline is infinite.** A call without one can hang forever, which is
> exactly what bit us with Ollama in phase 1. Set a deadline on every call.

> [!IMPORTANT]
> **A deadline on the client says nothing about the server.** When a write times out, the
> server may have finished it, be in the middle of it, or never have started it. That's why
> write tools need idempotency keys (this phase) before anything retries them.

### Status codes

Every call ends with a status: `OK` or one of 16 codes plus a message. The ones you'll
map to:

| Code | Means | Retry? |
|---|---|---|
| `INVALID_ARGUMENT` | The request itself is bad, whatever the state. | No |
| `NOT_FOUND` | The thing named doesn't exist. | No |
| `ALREADY_EXISTS` | Create of something that exists. | No |
| `FAILED_PRECONDITION` | Valid request, wrong state (e.g. order not pending). | No, until the state changes |
| `DEADLINE_EXCEEDED` | Ran out of time. | Only if idempotent |
| `UNAVAILABLE` | Server down or overloaded, transient. | Yes, with backoff |
| `INTERNAL` | A bug on the server. | No |

The **health checking protocol** (`grpc.health.v1.Health/Check`) is a standard service
every gRPC server can expose; Kubernetes probes call it directly. **Server reflection**
lets tools like `grpcurl` discover services without the `.proto` file.

**Official reading:** [Protobuf language guide (proto3)](https://protobuf.dev/programming-guides/proto3/),
[gRPC core concepts](https://grpc.io/docs/what-is-grpc/core-concepts/),
[Deadlines](https://grpc.io/docs/guides/deadlines/),
[Status codes](https://grpc.io/docs/guides/status-codes/),
[Health checking](https://grpc.io/docs/guides/health-checking/),
[buf breaking rules](https://buf.build/docs/breaking/rules/).

---

## 2. MCP (Model Context Protocol)

### What it is

MCP standardizes how an AI application (the **client**, inside the **host**, e.g. our
orchestrator) talks to a **server** that offers it capabilities. Messages are **JSON-RPC
2.0**: a request has `jsonrpc`, `id`, `method`, `params`; the reply has the same `id` and a
`result` or an `error`.

A server offers three kinds of thing:

| Capability | Controlled by | Example |
|---|---|---|
| **Tools** | the model (it decides to call them) | `cancel_pending_order` |
| **Resources** | the application (it decides what to load as context) | a policy document |
| **Prompts** | the user (they pick a template) | "summarize this ticket" |

The calls you'll make by hand: `tools/list` (names, descriptions, JSON Schema for the
arguments) and `tools/call` (name + arguments, returns content blocks, with `isError` for
a tool-level failure).

### Streamable HTTP, stateless since 2026-07-28

The transport for remote servers is **Streamable HTTP**: one endpoint (e.g. `/mcp`), each
client message is an HTTP `POST`. The server answers each request with either plain JSON
(`Content-Type: application/json`) or an SSE stream (`text/event-stream`) that carries
progress before the final result; the client must handle both.

The 2026-07-28 revision made the protocol **stateless**:

- **No sessions.** The `Mcp-Session-Id` header and protocol-level sessions are gone; a
  server must not mint session ids.
- **No handshake.** The `initialize` / `notifications/initialized` exchange is removed.
  Instead, **every request carries** the protocol version and client capabilities in
  `params._meta` (`io.modelcontextprotocol/protocolVersion`,
  `io.modelcontextprotocol/clientCapabilities`); a request without them gets HTTP 400.
- **Routing headers.** Every POST carries `MCP-Protocol-Version` (must match `_meta`) and
  `Mcp-Method`; `tools/call`, `resources/read` and `prompts/get` also carry `Mcp-Name`. A
  gateway can route and rate-limit without parsing the body.
- **No server-to-client GET stream**: a server answers `GET` with 405.

> [!IMPORTANT]
> **Stateless means any replica can serve any request.** Nothing about the client lives in
> one pod's memory, so a plain round-robin load balancer works, a pod can die mid-
> conversation, and the HPA can add or remove replicas freely. Where state is needed (our
> per-episode retail database, idempotency records), it lives in another service or in
> Postgres, keyed by something the request carries (`episode_id`, the idempotency key).

> [!WARNING]
> Blog posts and SDK examples from 2025 show `initialize` and `Mcp-Session-Id`. That's the
> old revision. Check which revision your SDK version speaks.

**Official reading:** [Specification 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28),
[Streamable HTTP transport](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http),
[Changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog),
[Release post](https://blog.modelcontextprotocol.io/posts/2026-07-28/).

---

## 3. OAuth 2.1 for MCP

### The roles

| OAuth role | In this project |
|---|---|
| **Resource owner** | Whoever the access is on behalf of (here: the platform; agents act as themselves). |
| **Client** | The agent (orchestrator, specialists) calling MCP servers. |
| **Authorization server (AS)** | Keycloak: authenticates clients and issues tokens. |
| **Resource server (RS)** | Each MCP server: accepts or rejects tokens. It never issues them. |

An **access token** here is a signed **JWT**. Its claims that matter:

| Claim | Meaning | The RS must check |
|---|---|---|
| `iss` | who issued it | equals our Keycloak realm |
| `aud` | who it's for | **contains this server's own identifier** |
| `exp` | expiry (Unix seconds) | not in the past (allow small clock skew) |
| `scope` | what it allows (space-separated) | includes the scope this tool needs |
| `sub` | the subject (which client/agent) | recorded in the audit log |

The signature is checked with the AS's public keys, fetched from its **JWKS** endpoint
and cached. The RS never calls the AS per request.

Agents talk to services with no human present, so they use the **client credentials**
grant: the agent authenticates to Keycloak with its own id and secret and gets a token
directly.

### What the MCP spec adds

- **Protected Resource Metadata (RFC 9728) is mandatory.** Each MCP server publishes a JSON
  document at `/.well-known/oauth-protected-resource` naming its resource identifier and
  its authorization server(s). Clients use it to find where to get a token.
- **Discovery starts from a 401.** A request with no or a bad token gets `401` with
  `WWW-Authenticate: Bearer resource_metadata="https://.../.well-known/oauth-protected-resource"`.
- **Audience binding (RFC 8707).** Clients send a `resource` parameter (the server's
  canonical URI) when requesting a token; servers **must** reject tokens not issued for
  them.
- **Too little scope is a 403**, with `WWW-Authenticate: Bearer error="insufficient_scope", scope="..."`,
  so the client knows which scope to ask for.
- **No token passthrough.** An MCP server must not forward the token it received to
  another service. When the MCP server calls the gRPC domain service, that's a separate
  trust hop.
- Client registration: pre-registration first, then **Client ID Metadata Documents**;
  Dynamic Client Registration is deprecated as of 2026-07-28. We pre-register every agent
  in Keycloak.

> [!WARNING]
> **Check the audience.** A server that accepts any valid token from Keycloak lets a token
> meant for the orders server be replayed against the billing server. Keycloak doesn't put
> your server in `aud` by default: you add an audience mapper (via a client scope) per
> resource server.

**Official reading:** [MCP authorization (2026-07-28)](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization),
[OAuth 2.1 draft](https://datatracker.ietf.org/doc/draft-ietf-oauth-v2-1/),
[RFC 9728 Protected Resource Metadata](https://datatracker.ietf.org/doc/html/rfc9728),
[RFC 8707 Resource Indicators](https://datatracker.ietf.org/doc/html/rfc8707),
[RFC 7519 JWT](https://datatracker.ietf.org/doc/html/rfc7519),
[Keycloak server admin guide](https://www.keycloak.org/docs/latest/server_admin/).

---

## 4. Kubernetes basics

| Object | What it is |
|---|---|
| **Pod** | One or more containers scheduled together, sharing a network address. Disposable: never fix a pod, replace it. |
| **Deployment** | "Keep N replicas of this pod template running." Rolls out new versions gradually and replaces dead pods. |
| **Service** | A stable name and virtual IP in front of a set of pods (picked by labels), load-balancing across the ready ones. |
| **Secret** / **ConfigMap** | Values mounted into pods as env vars or files. Here, Secrets are created from `.env`, never from Helm values. |
| **HPA** | HorizontalPodAutoscaler: changes a Deployment's replica count from a metric. |

### Probes

| Probe | Question | On failure |
|---|---|---|
| **Startup** | Has it finished starting? | Other probes wait; after the limit, restart. |
| **Liveness** | Is the process stuck? | **Restart the container.** |
| **Readiness** | Can it take traffic right now? | Removed from the Service's endpoints; no restart. |

Kubernetes can probe a gRPC server's health service directly (`grpc:` probe, stable since
1.27), so the domain service needs no HTTP endpoint for probes.

> [!WARNING]
> **Liveness must not check dependencies.** If liveness checks Postgres, a database outage
> makes Kubernetes restart every pod in a loop, which fixes nothing and adds load when
> Postgres comes back. Dependencies belong in readiness.

### Requests, limits, HPA

- **Requests** are what the scheduler reserves for the container; **limits** are the
  ceiling. Over its CPU limit a container is **throttled**; over its memory limit it is
  **OOM-killed**.
- The HPA computes `desired = ceil(current × currentMetric / target)`. With CPU, the metric
  is usage as a **percentage of the request**, so without requests the HPA can't work.

> [!WARNING]
> **CPU is a poor signal for I/O-bound services.** An MCP server spends its time waiting on
> gRPC and the network, so CPU stays low while requests queue up. Scaling on CPU then
> scales too late or never. Better signals are in-flight requests or latency, through
> custom metrics; we start with CPU and measure in the load tests (phase 6).

**Helm** packages these YAML objects as a **chart** with templated values; an **umbrella
chart** has one sub-chart per service. **kind** runs a Kubernetes cluster inside Docker
containers on your laptop; images you build locally must be loaded into it
(`kind load docker-image`), because the cluster can't see your Docker image cache.

**Official reading:** [Kubernetes concepts: workloads](https://kubernetes.io/docs/concepts/workloads/),
[Service](https://kubernetes.io/docs/concepts/services-networking/service/),
[Liveness, readiness and startup probes](https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/),
[Resource management](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/),
[HPA](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/),
[kind quick start](https://kind.sigs.k8s.io/docs/user/quick-start/),
[Helm chart template guide](https://helm.sh/docs/chart_template_guide/).

---

## How the four fit together in phase 2

```mermaid
flowchart LR
    A[agent] -- "1. client credentials" --> K[Keycloak]
    K -- "JWT: aud=orders-mcp, scope=orders:read" --> A
    A -- "2. POST /mcp tools/call<br/>Bearer JWT" --> M["MCP server<br/>(stateless, N replicas)"]
    M -- "3. check sig, iss, aud, exp, scope" --> M
    M -- "4. gRPC + deadline<br/>episode_id" --> D["domain service<br/>(τ² retail tools)"]
    M -- "idempotency key (writes)" --> P[(Postgres)]
```
