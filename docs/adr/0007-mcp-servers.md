# 0007. MCP servers: stateless, τ²'s tool definitions, a shared kit

- **Status:** accepted
- **Date:** 2026-12-22

## Context

Agents reach the domain service through two MCP servers, orders and billing, on spec
2026-07-28. Platform-mode scores must match benchmark mode, so an agent should see the same
tool names, descriptions, schemas and result strings as τ² gives it.

## Decision

- **Python MCP SDK 2.x, low-level `Server`,** because tool schemas are given as JSON, not
  derived from Python signatures. Streamable HTTP with plain JSON responses, no sessions.
- **Split by consequence:** orders serves `AccountService` and `OrderService` (11 tools),
  billing serves `BillingService` (3 tools that move money), so scopes and replicas can
  differ.
- **Tool definitions are τ²'s, copied into each app's `tools.json`;** a test fails if they
  drift. The servers need no τ² install.
- **`episode_id` travels in `params._meta["opsdesk.dev/episode-id"]`,** set by the agent
  runtime. The model never sees or chooses it.
- **τ² tool errors** return `isError: true` with the text `"Error: <message>"`. Platform
  failures are JSON-RPC errors, never text the model reads as a result.
- **Arguments are validated against the schema,** unknown names included, before any
  backend call.
- **Shared code is `mcp-server-kit` from the start,** since two servers need it now. A
  `ToolBackend` protocol separates it from gRPC.

## Alternatives rejected

- **The SDK's `MCPServer` with decorated functions.** 14 hand-written signatures and
  docstrings, a second copy of τ²'s tool definitions that could drift unnoticed.
- **Read schemas from τ² at runtime.** Puts τ² and its LLM libraries in every server image.
- **`episode_id` as a tool argument.** The model could get it wrong or reach another
  episode, and schemas would differ from benchmark mode.

## Consequences

- **No authentication yet** (added by [ADR 0009](0009-mcp-authorization.md)). Anyone who reaches a server can call it, and name any
  episode. Don't expose one until token validation lands (next phase 2 items).
- **Known parity gap:** for malformed arguments the error text is ours, not τ²'s. Replay
  compares write results, so such a call could raise a mismatch in platform mode. Settled
  by [ADR 0011](0011-platform-mode.md).
- Schemas equal τ²'s as JSON, but the SDK may reorder keys on the wire, so a rendered
  prompt can differ slightly from benchmark mode.
- τ²'s `calculate` and `transfer_to_human_agents` are not served. Platform mode needs them
  from somewhere (settled by [ADR 0011](0011-platform-mode.md): τ² runs them).
- A τ² upgrade means regenerating `tools.json`; the drift test says when.
