# The agent loop

## In one sentence

An agent is a loop: call the model with the whole conversation and the tool schemas, run
any tool calls it asks for, append the results, and repeat until it answers in text or
something outside the model stops it.

## How it works

The model never runs anything. It returns text that *asks* for a tool call (a name plus
JSON arguments); my code decides whether to run it, runs it, and sends the result back.
The API is stateless, so every request carries the full history: system prompt, every
message, every tool call and every result. An agent's "memory" is the list I keep
re-sending.

```
messages = [first user message]
for step in range(MAX_STEPS):
    reply = model(system, tools, messages)
    messages.append(reply)
    if not reply.tool_calls:
        return reply.text                 # final answer
    messages.append(run_all(reply.tool_calls))  # all results, one message
raise StepLimitExceeded
```

In this repo there are **two loops with two owners**:

```
τ² orchestrator (agent loop, owned by τ²)
 ├─ user simulator message ─┐
 │                          ▼
 │      Tau2BaselineAgent.generate_next_message
 │         └─ turn graph (reply loop, owned by us)
 │              call_model ──invalid & attempts left──┐
 │                 ▲                                  │
 │                 └──────────────────────────────────┘
 │              valid reply / no attempts left -> END
 ├─ reply is tool calls -> τ² runs them -> results come back as the next turn
 └─ reply is text      -> goes to the user simulator
```

- The **agent loop** (model, tools, model) belongs to τ² in benchmark mode. Each pass is
  one `generate_next_message` call.
- The **reply loop** belongs to our LangGraph graph: within one turn, keep calling the
  model until the reply can be sent (not empty, valid JSON arguments, not text and tool
  calls together). At most `max_attempts` (3), with a one-off "nudge" message on retry that
  is never stored in the history.

LangGraph pieces used: a `StateGraph` with typed state (`TurnState`), one node
(`call_model`) that returns a partial update, a reducer (`operator.add`) so token counts
add up across attempts, a conditional edge (`route`) that picks retry or `END`, and a
recursion limit of `max_attempts + 1` super-steps so a routing bug fails fast.

## What surprised me / what I got wrong at first

- The model can return an **empty reply** exactly where a write call belongs. The spike
  saw it with thinking off on the 27B model; τ² aborts the episode on an empty message.
- A reply can hold **text and tool calls together**, which τ² also rejects. We keep the
  calls and drop the text ("Let me check that") instead of paying for a retry.
- Retrying the same request at temperature 0 tends to give the same bad reply, hence the
  nudge.
- A graph with a tool node would never run that node here: τ² runs the tools.
- τ²'s `agent_cost` is always `None` for text runs (its canned greeting has no cost), so
  we sum costs ourselves.

## Trade-offs and alternatives

- **Where the loop lives.** Benchmark mode (τ² runs tools, our graph covers one turn)
  versus platform mode (phase 2: our MCP servers run tools, the graph grows a tool node).
  One turn graph now keeps the scores comparable to the leaderboard's setup.
- **LiteLLM directly vs a LangChain chat model.** LangChain brings `bind_tools` and
  `add_messages` but adds a message conversion on both sides and makes Ollama's `think`
  flag and usage/cost harder to reach. Switching later touches one node.
- **When every attempt fails: raise vs send a fallback text.** A fallback ("Sorry, could
  you repeat that?") keeps the episode going but hides an agent fault as an ordinary
  failure. Raising `EmptyReplyError` makes it an *error*, reported apart from pass^k.
- **Stopping the loop.** Step limit, token/cost budget, wall-clock deadline, per-call
  timeout. We use all of them at different levels: `max_attempts` + recursion limit per
  turn, τ²'s max steps per episode, a per-call `timeout`, a per-episode wall-clock
  timeout, and the per-run cost cap.

## How it shows up in this repo

- [`baseline.py`](../../apps/orchestrator/src/orchestrator/baseline.py): `TurnState`,
  `call_model`, `parse_reply`, `route`, the graph and `BaselineAgent`.
- [`tau2_agent.py`](../../apps/orchestrator/src/orchestrator/tau2_agent.py):
  `Tau2BaselineAgent` (a τ² `HalfDuplexAgent`), agent factory, `register()`.
- [orchestrator component doc](../components/orchestrator.md),
  [ADR 0003](../adr/0003-baseline-agent-design.md),
  [ADR 0002](../adr/0002-tau2-integration.md),
  [phase 1 primer §1](primers/01-phase-1.md).

## Interview questions I can now answer

- **Draw the agent loop. Where can it loop forever, and how do you stop it?** Model,
  tool calls, results, model again. It can loop forever by retrying a failing tool,
  alternating between lookups, or "checking once more"; inside one turn, by retrying an
  invalid reply. Stop it from outside the model: a step limit, a recursion limit, a
  token/cost budget, per-call and per-episode timeouts. Decide what the user sees when one
  trips (here: the episode is recorded as an error).
- **Who executes a tool call?** My code, never the model. That gap between "the model
  asked" and "the code ran it" is where auth scopes, policy checks, guardrails and human
  approval go.
- **Why does a long conversation get slow and expensive?** The API is stateless: each call
  re-sends the whole history. Prompt caching (a prefix match) is the main lever.
- **What does LangGraph add over a hand-written loop?** An explicit graph with typed state,
  reducers, conditional edges, a recursion limit, and later checkpointing and interrupts.
  The loop itself is ~10 lines.
