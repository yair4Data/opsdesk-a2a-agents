# 0011. Platform mode: route τ²'s tool calls to the platform, check every answer

- **Status:** accepted
- **Date:** 2026-12-28

## Context

ADR 0002 planned option B: our services run the tools and τ² scores the result by replay.
ADR 0007 left two gaps: τ²'s two generic tools are not served, and malformed arguments get
our error text, not τ²'s. We also have to show that platform mode scores the same as
benchmark mode.

## Decision

- **Only tool execution moves.** τ² still runs the conversation, plays the user and scores.
  `route_tools` replaces `get_response` on the episode's τ² environment, so the two modes
  differ in one place, and `Tau2TaskSource` needs no second scoring path.
- **Every answer is checked against τ²'s, during the episode.** τ²'s own environment runs the
  same call, and a different text or error flag raises `ToolParityError`, which makes the
  episode an *error*, not a failure. If every tool answer is identical, a difference in score
  can only come from the models.
- **Calls the platform refuses before running** (bad arguments) carry
  `_meta["opsdesk.dev/rejected"]` and are recorded with τ²'s `execution_status="rejected"`,
  which its replay skips. This closes ADR 0007's gap.
- **`calculate`, `transfer_to_human_agents` and tool names the model made up stay with τ²:**
  they touch no domain state.
- **Ports in `opsdesk_contracts.tools`** (`ToolPlatform`, `ToolSession`). The τ² adapter knows
  nothing of MCP; the orchestrator app implements the port.
- **The agent runtime is the only layer that retries,** through the new `resilience` block:
  only when no reply arrived, and with the same idempotency key.
- **Tokens come from the MCP SDK's `ClientCredentialsAuth`,** as `agent-orchestrator`.
- **`--mode benchmark` stays the default,** since it needs no cluster.

## Alternatives rejected

- **Compare the scores of two runs task by task** (ADR 0002's plan). The models are not
  perfectly repeatable, so a flipped task would not say whether a tool or a model caused it.
- **Rely on τ²'s strict replay alone.** It compares writes only, and only at the end.
- **Imitate τ²'s error text for bad arguments.** That text is Python's own `TypeError`
  wording, which would tie the kit to the benchmark.
- **Retry in the MCP servers as well.** Layers multiply: 3 tries on top of 3 is 9 calls to a
  service that is already struggling.

## Consequences

- The reference copy needs τ²'s data on the eval machine, the same version as in the domain
  image. A mismatch shows up as parity errors.
- The platform is stricter than τ² on malformed arguments: τ² may accept a wrong type that the
  schema refuses. The agent then sees an error it would not see in benchmark mode.
- A domain service restart still ends its running episodes (ADR 0006).
