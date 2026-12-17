# 0003. Baseline agent: one LangGraph turn graph that calls LiteLLM directly

- **Status:** accepted
- **Date:** 2026-12-17

## Context

Phase 1's baseline is one agent with every tool and the policy in its system prompt,
plugged into τ²-bench as a `HalfDuplexAgent` (ADR 0002). τ² decides the shape: each turn it
sends the agent one user message or tool result(s) and expects one assistant message back,
either text or tool calls. τ² runs the tools itself. Three questions came up while building it:

1. **What does the LangGraph graph cover?** τ² already runs the outer agent loop (model →
   tools → model), so a graph with a tool-running node would never get to use it.
2. **How does the graph call the model?** LangGraph is usually paired with LangChain chat
   models (`ChatOllama`, `ChatLiteLLM`, ...), which use LangChain message types.
3. **What happens when the model returns an empty or malformed reply?** The spike saw the
   27B model return an empty reply where a write call belonged (ADR 0001), and τ² aborts the
   episode on an empty message.

## Decision

- **The graph covers one turn:** `call_model`, then a conditional edge that loops back to
  `call_model` while the reply is invalid and attempts remain (default 3), else ends. Tools
  appear in the graph only as schemas. The agent holds no conversation state: τ²'s
  per-episode state object holds the history, and each turn passes the whole conversation
  into the graph.
- **The node calls `litellm.completion` with OpenAI-format dict messages**, the same client
  and message format τ² uses for its user simulator and judge. The model stays a LiteLLM
  string (ADR 0001), and `llm_args` (temperature, `timeout`, `think`) pass through as-is.
- **Invalid replies:** an empty reply, or tool arguments that aren't a JSON object, are
  retried. The retry call adds a one-off user message naming the problem; that message
  isn't kept in the history. Text sent together with tool calls is dropped and the calls
  kept, because τ² rejects a message that has both. If no attempt gives a valid reply, the
  agent raises `EmptyReplyError`. The exception propagates out of τ²'s `run_simulation`
  and the eval runner records the episode as an error (corrected 2026-12-17: an earlier
  version said τ² ends it as an agent error; τ² only catches its own `AgentError`). Attempts,
  retries and the rejection reasons go on each message's `raw_data`, so the eval runner can
  sum retries per episode.

## Alternatives rejected

- **A LangChain chat model (`ChatLiteLLM`, `ChatOllama`).** The idiomatic LangGraph route,
  and it brings `bind_tools` and `add_messages`. But it adds a conversion layer on both sides
  (τ² messages → LangChain → provider), and passing Ollama's `think` flag and reading usage
  and cost through it is less direct. The spike proved the LiteLLM path with this model. If
  phase 3's subgraphs or checkpointing need LangChain messages, switching is limited to one
  node.
- **A full ReAct graph with a tool node (`create_react_agent`).** Its tool node would never
  run in benchmark mode, because τ² runs the tools. It may return in platform mode
  (phase 2), where our MCP servers run the tools.
- **Retrying without a nudge.** At temperature 0, the same request tends to give the same
  empty reply.
- **Sending a fallback text ("Sorry, could you repeat that?") after the last failed
  attempt.** It would keep the episode going, but hide an agent fault inside an ordinary
  failed task. Raising makes it an error, which the runner reports separately from pass^k
  (ADR 0002).
- **Retrying a text + tool-call reply.** Costs a model call for no gain: the tool calls are
  the action, and the text is usually a preamble ("Let me check that").

## Consequences

- τ²'s per-run `agent_cost` is always `None` for text runs, because τ²'s canned greeting
  ("Hi! How can I help you today?") has no cost. The eval runner sums agent message costs
  itself.
- Cost for local (`ollama*`) models is 0. For a hosted model LiteLLM has no price for, the
  cost is `None` (unknown), never 0, so the cost cap can't be fooled by a missing price.
- τ² v2.0.0 imports `audioop`, which Python 3.13 removed. The app depends on `audioop-lts`
  (the backport) until τ² fixes it.
- Swapping the model client later means changing one node and the `Completion` type.
