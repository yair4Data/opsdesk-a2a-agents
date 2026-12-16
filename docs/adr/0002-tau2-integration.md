# 0002. Plugging into τ²-bench: a custom agent now (A), replay-scored platform runs later (B)

- **Status:** accepted
- **Date:** 2026-12-16

## Context

The phase 1 spike read τ²-bench v2.0.0's agent interface and evaluator, and ran retail task 0
end to end with every LLM role on local Qwen3.8 (script: `scratch/spike_one_task.py`, not
committed). The plan asked which of two ways our system plugs in:

- **Option A (benchmark mode):** a τ² agent class forwards each turn to our agent; τ²'s own
  environment runs the tools.
- **Option B (platform mode):** our services (gRPC domain service behind MCP) run the tools,
  and τ² scores the result.

What the code showed:

1. **The agent interface is small.** A text agent subclasses `HalfDuplexAgent` and
   implements two methods: `get_init_state(message_history)` and
   `generate_next_message(message, state) -> (AssistantMessage, state)`. The input is a user
   message or tool result(s); the output is text *or* tool calls, never both (τ²'s
   validator rejects an empty message and aborts the episode). External code registers an
   agent with `registry.register_agent_factory(factory, name)`, so τ² itself is never
   edited.
2. **τ² has a layered Python API**, not only a CLI: `build_text_orchestrator(config, task)`
   builds an episode, `run_simulation(orchestrator)` runs and scores it, and
   `evaluate_simulation(...)` scores a finished conversation on its own.
3. **Scoring replays the conversation; it never reads a live database.** The evaluator
   builds a fresh environment, replays every tool call recorded in the message list
   (strict mode: each replayed result must equal the recorded one, or it raises), and
   compares that database's hash with a "gold" database built by replaying the task's
   reference actions.
4. **Some LLM roles default to paid OpenAI models with no CLI override.** The user simulator
   and `COMMUNICATE` judge have flags, but the NL-assertion judge is a constant
   (`tau2.config.DEFAULT_LLM_NL_ASSERTIONS = gpt-5.4-mini`). In retail, 112 of 114 tasks
   are scored on `DB × NL_ASSERTION` and 40 of them have assertions, so this judge decides
   pass/fail for 40 tasks. Keeping it local (ADR 0001) requires setting it from Python.
5. **No timeouts by default.** One spike episode hung for 70 minutes on an Ollama request
   that never returned; τ² has no per-call or per-episode limit unless you pass one.

## Decision

**Week 1: Option A, driven from Python.** Our eval runner calls τ²'s layered API directly
(`build_text_orchestrator` + `run_simulation`), not the `tau2 run` CLI. A factory registered
under our own agent name wraps the LangGraph baseline as a `HalfDuplexAgent`. τ² runs the
tools, the user simulator and the scoring. Our runner owns everything around an episode:
concurrency, Postgres trajectories, the cost cap, timeouts and the judge-model override.

**Week 2: Option B, scored by replay.** Our services run the tools. At the end of an episode
we convert our trajectory into τ²'s message list (each tool call followed by its result) and
call `evaluate_simulation`. There is no database export. Because strict replay compares
outputs exactly, **the gRPC domain service wraps τ²'s own retail tool implementations and
data** rather than reimplementing them, so outputs match byte for byte.

Both modes keep running; a check in the runner flags any task whose A and B results
disagree.

## Alternatives rejected

- **Use the `tau2 run` CLI.** Simplest, but it can't keep the NL-assertion judge local, and
  it would own concurrency, retries and result files that our runner must own (Postgres,
  cost cap, pass^k).
- **Option B with a database export.** The plan's first idea. τ²'s evaluator has no entry
  point that takes a database; it always rebuilds state by replay, so an export would need a
  fork of the evaluator.
- **Reimplement the retail tools in our domain service.** Any difference in output text
  (number formatting, field order) fails strict replay; lenient replay (`strict=False`)
  would hide real bugs. Wrapping τ²'s implementations avoids both.
- **Fork τ²-bench.** Not needed: registration and the Python API cover every hook we use.

## Consequences

- Scores from mode A stay comparable with any other τ² v2.0.0 run that uses the same
  models (ADR 0001), because τ² runs the tools and the scoring unchanged.
- The runner must override `tau2.evaluator.evaluator_nl_assertions.DEFAULT_LLM_NL_ASSERTIONS`
  (a module attribute set at import) and record the judge model in `eval_run`. A unit test
  checks the override took effect, because a τ² upgrade that renamed the constant would
  silently fall back to the paid default.
- The runner sets a per-call LLM timeout and a per-episode wall-clock timeout (τ²'s
  `timeout`), and treats an aborted episode as an error, not a failure, in pass^k.
- Our agent wrapper must never return an empty message: it retries a malformed or empty
  model response a bounded number of times and counts the retries per episode.
- Option B ties the domain service to τ²'s Python code for retail. That's acceptable: the
  service's job is to serve the benchmark's domain behind our protocols.
