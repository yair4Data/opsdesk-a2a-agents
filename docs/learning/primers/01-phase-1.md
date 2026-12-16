# Phase 1 primer: the agent loop, τ²-bench, and measuring agents

Read this before building phase 1, then the official pages linked in each section. It covers
the phase's three "Learn first" topics. Facts about τ²-bench are as of **τ-bench 2.0**
(December 2026); check the repo if you read this much later.

---

## 1. Tool calling and the agent loop

### What actually happens on the wire

A model never runs a tool. It can only produce text that *asks* for a tool to be run. Your
code does the running. One round trip looks like this (Anthropic Messages API shapes; other
providers differ only in field names):

1. **You send** the conversation plus a list of tool definitions. Each definition is a name,
   a description, and a JSON Schema for its input:
   ```json
   {"name": "get_order", "description": "Look up an order by ID.",
    "input_schema": {"type": "object",
                     "properties": {"order_id": {"type": "string"}},
                     "required": ["order_id"]}}
   ```
2. **The model replies** with `stop_reason: "tool_use"` and one or more `tool_use` content
   blocks, each with its own `id`:
   ```json
   {"type": "tool_use", "id": "toolu_01A", "name": "get_order", "input": {"order_id": "#W123"}}
   ```
3. **You execute** the function yourself, with the arguments the model chose.
4. **You send back** the whole conversation so far, plus a `user` message holding one
   `tool_result` block per call, matched by `tool_use_id`:
   ```json
   {"type": "tool_result", "tool_use_id": "toolu_01A", "content": "{\"status\": \"delivered\"}"}
   ```
   If the tool failed, you still send a result, with `"is_error": true` and the error text,
   so the model can recover (retry, ask the user, apologise).
5. **Repeat** until the model replies with `stop_reason: "end_turn"`: a final text answer.

> [!IMPORTANT]
> **The API is stateless.** Every request carries the *entire* conversation: system prompt,
> every message, every tool call and every tool result. "Memory" in an agent is just the
> list you keep re-sending. That's why long conversations get slow and expensive, and why
> prompt caching (below) matters.

> [!IMPORTANT]
> **The model chooses; your code decides.** The model chooses *which* tool and *what
> arguments*. Your code decides whether the call actually runs. Every safety layer in later
> phases (OAuth scopes, policy checks, guardrails, human approval) sits in that gap between
> "the model asked" and "the code executed".

**Parallel tool calls.** One reply can contain several `tool_use` blocks (e.g. look up two
orders at once). Execute them (concurrently if you like) and return **all** their
`tool_result` blocks in a **single** message. Splitting them across messages teaches the
model to stop calling tools in parallel.

**OpenAI-style APIs** (and LiteLLM, which τ²-bench uses) express the same idea differently:
the assistant message has a `tool_calls` list, and each result is a separate message with
`role: "tool"` and a `tool_call_id`. Same loop, different JSON.

### The loop, as code shape

```
messages = [user's first message]
for step in range(MAX_STEPS):
    reply = model(system, tools, messages)
    messages.append(reply)
    if reply has no tool calls:
        return reply.text                  # final answer
    results = [run(call) for call in reply.tool_calls]
    messages.append(results)               # all results, one message
raise StepLimitExceeded
```

That's essentially all an agent framework does at its core. LangGraph adds an explicit graph
(nodes, edges, typed state), checkpointing between steps, and interrupts for human approval.
The phase 1 Explore exercise is writing this loop by hand in `scratch/`, so you can see
exactly what LangGraph is doing for you.

> [!WARNING]
> **Loops don't end on their own.** A model can keep calling tools forever: retrying a
> failing tool, alternating between two lookups, or "checking once more". Something outside
> the model has to stop it: a step limit, a token or cost budget, a wall-clock deadline. Think
> about which of these you'd want in production and what the user should see when one trips.

### Prompt caching, briefly

Because every request re-sends the same prefix (tools, system prompt, policy, earlier
turns), providers let you cache it. The cache is a **prefix match**: everything up to a
marked point is stored, and the next request that starts with exactly the same bytes reads
it at a fraction of the price. Any change anywhere in the prefix (a timestamp in the system
prompt, tools listed in a different order) invalidates everything after it. Keep stable
content first and volatile content last, and check the response's `usage` fields
(`cache_read_input_tokens`) to confirm hits. This is the main cost lever in the plan's
section 10.

**Read:** [Anthropic tool use overview](https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview) ·
[prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)

---

## 2. τ²-bench

**Papers:** τ-bench, [arXiv 2406.12045](https://arxiv.org/abs/2406.12045) (defines pass^k) ·
τ²-bench, [arXiv 2506.07982](https://arxiv.org/abs/2506.07982) ("Evaluating Conversational
Agents in a Dual-Control Environment"). **Repo:** [sierra-research/tau2-bench](https://github.com/sierra-research/tau2-bench) (MIT).

### What one episode is

A **task** is a customer-service situation in a **domain**. Each domain has:
- a **policy** (`policy.md`): the rules the agent must follow, e.g. "cancellations are allowed
  only within 24 hours of booking";
- a **database** (`db.json`): users, orders, flights, accounts;
- **agent tools** (`tools.py`): functions that read and write that database.

Two LLMs talk to each other:
- **Your agent**, given the policy and the tools.
- **A user simulator**, an LLM given a hidden scenario: who they are, what they want, what
  they know, and how to behave ("you're impatient; if refused, ask for a manager").

The episode ends when the user simulator decides it's done (or a limit is hit). Then it's
scored.

**Dual-control** is τ²'s addition over the original τ-bench: in some domains (telecom is the
main one) the *user* also has tools, acting on their own device, like toggling airplane mode
or checking signal. The agent can't fix the problem alone. It has to guide the user to take
the right actions, which tests communication as well as tool use.

**Domains now:** `airline`, `retail`, `telecom` (the classic three), plus `banking_knowledge`
(retrieval over 700+ documents; relevant to phase 5) and `intake`, plus `mock` for testing.

### How success is judged

> [!IMPORTANT]
> **τ²-bench judges the end state, not the path.** Each task stores one *reference* sequence
> of correct actions. The evaluator replays it on a fresh database to get the **target
> state**. It gets the agent's state the same way: it replays the tool calls recorded in the
> conversation on another fresh database, checking each replayed result matches the recorded
> one, then compares the two by hash. Your agent can take a different route (different
> lookups, a different order) and still pass, as long as the final state matches.

A task's `reward_basis` lists which checks count. The reward is their **product**, so every
check must pass and each episode scores 0 or 1:

| Check | Passes when |
|---|---|
| `DB` | The final database matches the target state (compared by hash). |
| `COMMUNICATE` | The agent told the user each required piece of information (e.g. the refund amount). Checked by an LLM judge by default. |
| `ENV_ASSERTION` | Specific assertions about the environment hold. |
| `ACTION` | Specific tool calls were made. Not used in airline, retail or telecom; appears in a few `banking_knowledge` tasks. |
| `NL_ASSERTION` | An LLM judge agrees with each natural-language statement in the task. Labelled experimental, but it gates almost all retail tasks (below). |

The default basis is `["DB", "COMMUNICATE"]`, but each task can set its own. In v2.0.0
**retail**, 112 of 114 tasks use `["DB", "NL_ASSERTION"]`. 72 of those have no assertions
(that check then scores 1 without calling a judge), so the NL-assertion judge decides 40
tasks. That judge's model is a constant in `tau2/config.py` (`gpt-5.4-mini`), with no CLI
flag: to keep it local you set it from Python ([ADR 0002](../../adr/0002-tau2-integration.md)).

> [!WARNING]
> **"Doing nothing" can be correct.** Many tasks require the agent to *refuse*: the policy
> forbids the cancellation, so the target state is the unchanged database. An agent that's
> eager to help and does the cancellation fails the `DB` check. These tasks measure policy
> adherence, which is what the phase 4 policy checker is for.

### The agent interface (what you'll read in the spike)

- Text agents subclass `HalfDuplexAgent`. The constructor receives `tools` and
  `domain_policy`. You implement `get_init_state(message_history)` and
  `generate_next_message(message, state)`, which takes the user's or a tool's message and
  returns the agent's next message (text or tool calls).
- The built-in `LLMAgent` is the reference implementation.
- Custom agents are registered with `registry.register_agent_factory(...)` and selected with
  `tau2 run --agent <name>`.
- A run: `tau2 run --domain retail --agent-llm <model> --user-llm <model> --num-trials 4 --num-tasks 10`.
  Concurrency is set with `--max-concurrency`; `--seed` (default 300) fixes randomness.

The spike's question is where your system plugs in. **Option A** (benchmark mode): a custom
agent class whose `generate_next_message` forwards the turn to your Agent API, while τ² runs
the tools. **Option B** (platform mode): your own services run the tools, and τ²'s evaluator
scores the conversation, which must include each tool call and its result in τ²'s message
format, since scoring replays them (see above).

> [!WARNING]
> **Version and provider traps for this project:**
> - **τ-bench 2.0 scores aren't comparable to 1.x.** To compare against older published
>   numbers, use the `v1.0.1` tag. Pick one version, pin it, and record it in an ADR.
> - **The defaults are OpenAI models.** The user simulator defaults to an OpenAI model, and so
>   does the `COMMUNICATE` judge. If your agent runs on a different provider, you either need
>   an OpenAI key too, or you override the user model (`--user-llm`) and the judge, which makes
>   your numbers less comparable to the leaderboard. Decide this before the first eval run, and
>   set spend limits.

---

## 3. Measuring agents: pass^k and noise

### pass@k vs pass^k

Run each task `n` times. For one task with `c` successes out of `n` trials:

- **pass@k**: the chance that **at least one** of k tries succeeds. Rises with k. Useful when
  you can check answers and keep the best one (code generation with tests).
- **pass^k** ("pass hat k"): the chance that **all** k tries succeed. Falls with k. This is
  **reliability**: would a customer who comes back k times get the right outcome every time?

τ-bench's unbiased estimator, averaged over tasks:

```
pass^k = mean over tasks of  C(c, k) / C(n, k)
```

`C(a, b)` is "a choose b": the share of all k-sized subsets of the n trials that are
all successes.

**Worked example.** A task run n = 4 times with c = 3 successes:
- pass^1 = C(3,1)/C(4,1) = 3/4 = 0.75
- pass^2 = C(3,2)/C(4,2) = 3/6 = 0.50
- pass^4 = C(3,4)/C(4,4) = 0/1 = 0 (it failed once, so "all four" never happened)

The same agent looks 75% good or 0% good depending on which question you ask. In τ-bench 2.0,
`tau2 run-pass3` reports `pass_hat_3`. The plan uses k = 4.

### Why small eval sets are noisy

Each task outcome is roughly a coin flip with success probability `p`. With `n` independent
tasks, the observed success rate has standard error:

```
SE = sqrt( p (1 - p) / n )          95% interval ≈ p ± 1.96 · SE
```

**Worked example:** n = 100 tasks, p = 0.5 → SE = sqrt(0.25/100) = 0.05 → 95% interval
≈ 50% ± 9.8 points. *(The phase 1 gate asks you to do this for 50 tasks at 70%.)*

What follows from it:
- **Small differences mean nothing at this size.** "Config B scored 4 points higher" on 50
  tasks is well inside the noise.
- **Compare paired.** Both configs run the *same* tasks, so compare them task by task (which
  tasks flipped from fail to pass, and which the other way). That's far more sensitive than
  comparing two overall percentages. McNemar's test is the standard tool.
- **Trials and tasks aren't the same.** Repeating trials measures how *consistent* the agent
  is on these tasks. Only more *tasks* tells you how well it generalises.
- **Hold everything else fixed.** Change one variable per comparison: agent model, prompt,
  user-simulator model and its temperature, τ² version, seed. Record them all in `eval_run`.

> [!IMPORTANT]
> **Report spread, not just a number.** "62% (95% CI 48–75%, n=50, k=4)" is an honest
> result. "62%" alone invites someone to over-read a 3-point win. This habit is what the
> phase 6 ablation table will be judged on.

---

## Decisions for this phase

Models and benchmark version are decided in
[ADR 0001](../../adr/0001-local-models-and-tau-bench-2.md): every role runs on Qwen3.8 27B
through Ollama, at no cost, and τ-bench
is pinned to `v2.0.0`. Hosted models stay possible as configuration.

## Check yourself (not the gate, just a warm-up)

- Trace one refund through the wire format: which messages exist after the model asks for a
  refund and the tool succeeds?
- Why does an agent that refunds a non-refundable order fail, even though it "helped"?
- A task has c = 2 of n = 4. What are its pass^1 and pass^2?
