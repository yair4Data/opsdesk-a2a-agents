# 0012. Router and specialists: narrow tools and policy, shared conversation

- **Status:** accepted
- **Date:** 2026-12-28

## Context

The baseline gives one model all 16 tools and the whole policy. Phase 3 splits the work so the
ablation table can show whether narrower agents help. Whoever plays the agent, τ² expects one
reply per turn (text or tool calls) and runs the tools itself (ADR 0002). On the local model each
model call takes 15 to 90 seconds, so an extra call per turn is expensive.

## Decision

- **Five agents, one graph:** `identity`, `router`, and the specialists `account`, `order` and
  `billing`. Each reuses the baseline's reply graph as a subgraph.
- **Identification is a gate in code.** Until a lookup tool has returned a user id, only
  `identity` runs, and it holds only the two lookup tools and the transfer tool. An id the
  customer types never counts.
- **The profile is loaded by code, not by a model.** Every specialist needs the order list and
  payment methods, so the graph issues `get_user_details` itself.
- **The router makes a plan:** an ordered list of (specialist, request). It holds no domain
  tools.
- **Specialists talk to the customer directly and stay active** until they call `hand_back`:
  `done` starts the next step, `not_mine` drops the plan and returns to the router. The router
  costs a call only when the work changes hands.
- **Context:**

  | | Shared | Narrow |
  |---|---|---|
  | Conversation, tool results included | all agents | |
  | Tools | | each agent's own |
  | Policy | general rules | the sections for its actions |
  | Assignment and notes from hand-backs | | in the system prompt, never in the conversation |

- **An agent can only call tools it was given.** Another name is rejected before it leaves the
  graph, and the model is asked again. A test checks each agent's tools against the scopes of its
  Keycloak client.
- **Hand-off loops are bounded:** after three plans in one turn, the router loses the `plan` tool
  and has to answer or transfer.
- **Policy slices are cut from τ²'s own policy text by heading.** A missing heading raises.
- **The baseline stays, unchanged,** as the ablation's reference: `--agent baseline|team`.

## Alternatives rejected

- **A router call on every customer message.** One extra model call per turn, mostly to conclude
  "same specialist as before", and one more chance to misroute a plain "yes".
- **A supervisor that rewrites the specialists' answers.** Twice the calls, and details such as
  amounts and ids can change on the way.
- **Specialists that hand off to each other directly.** No router, but every agent then has to
  know every other agent, and nobody owns a request with several parts.
- **Specialists that see only their assignment.** The smallest context, but the customer's
  confirmation, ids and payment choice are in the conversation, and a summary can lose them.
- **Leaving identification to the prompt.** The policy says so already, but a prompt can be
  argued with.

## Consequences

- In platform mode every call still uses the `agent-orchestrator` token, which has all scopes.
  Narrow tools are therefore enforced in this process only, until each agent uses its own OAuth
  client.
- Billing sees the whole conversation, address and email included. Once it is a separate A2A
  agent, what it receives becomes an explicit decision.
- `TeamState` (plan and notes) has to survive between turns. The τ² adapter keeps it for now;
  Postgres checkpoints replace that later in this phase.
- No claim yet that the team scores better than the baseline: that needs an eval run.
