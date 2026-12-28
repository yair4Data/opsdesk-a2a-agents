# orchestrator (app)

LangGraph agents for the opsdesk domain: the **single-agent baseline**, the **team** (a router
and specialists), and their τ²-bench adapter. A2A calls come later in phase 3.

| File | Role |
|---|---|
| [`baseline.py`](../../apps/orchestrator/src/orchestrator/baseline.py) | The turn graph and `BaselineAgent`. No τ² imports. |
| [`team.py`](../../apps/orchestrator/src/orchestrator/team.py) | Router + specialists, `TeamAgent` and `TeamState` ([ADR 0012](../adr/0012-specialist-team.md)). No τ² imports. |
| [`tau2_agent.py`](../../apps/orchestrator/src/orchestrator/tau2_agent.py) | `Tau2BaselineAgent` and `Tau2TeamAgent` (τ² `HalfDuplexAgent`s), their factories, `register()`. |
| [`platform_tools.py`](../../apps/orchestrator/src/orchestrator/platform_tools.py) | Platform mode: an episode's tool calls over MCP, with tokens, idempotency keys and retries ([ADR 0011](../adr/0011-platform-mode.md)). |
| [`run_eval.py`](../../apps/orchestrator/src/orchestrator/run_eval.py) | `opsdesk-eval` / `make eval`: wires this agent into [agent-evals](agent-evals.md). |

Design record: [ADR 0003](../adr/0003-baseline-agent-design.md), building on
[ADR 0002](../adr/0002-tau2-integration.md).

## What it does

Given the conversation so far, it produces the agent's **next reply**: a message to the
user, or one or more tool calls, never both or neither. It doesn't run tools. In benchmark
mode τ² runs them and sends the results back as the next turn; in platform mode the MCP servers
run them ([agent-evals](agent-evals.md#two-modes-who-runs-the-tools)). The agent can't tell.

## How the baseline works (one τ² turn)

```mermaid
sequenceDiagram
    participant T as τ² orchestrator
    participant A as Tau2BaselineAgent
    participant G as turn graph (LangGraph)
    participant M as model (LiteLLM → Ollama)
    T->>A: generate_next_message(user msg or tool results, state)
    A->>A: append to state.messages, convert to OpenAI dicts
    A->>G: invoke(system prompt + conversation)
    loop until a valid reply, at most max_attempts
        G->>M: completion(messages [+ one-off nudge], tools, llm_args)
        M-->>G: reply
        G->>G: parse_reply: valid? (route: END or call_model again)
    end
    G-->>A: TurnResult (content | tool_calls, attempts, tokens, cost)
    A-->>T: AssistantMessage (+ raw_data: reply_attempts, reply_retries, rejected)
    T->>T: run tool calls / pass text to user simulator
```

The graph:

```
START -> call_model --valid reply, or no attempts left--> END
            ^    |
            +----+ invalid reply, attempts left
```

## How the team works

```mermaid
flowchart TB
    S((turn starts)) --> N{who's next?}
    N -- "no customer identified" --> I[identity]
    N -- "profile not read yet" --> L["load_profile<br/>(no model call)"]
    N -- "nothing planned" --> R[router]
    N -- "first step of the plan" --> SP[account / order / billing]
    I --> E((reply))
    L --> E
    R -- "text or transfer" --> E
    R -- plan --> N
    SP -- "text or domain tool call" --> E
    SP -- hand_back --> N
```

| Agent | Can do | Policy it sees |
|---|---|---|
| identity | look a customer up, transfer | general rules |
| router | plan, transfer | general and action rules |
| account | read the profile and orders, change the default address | + domain basics |
| order | read orders and products, change address or items, exchange | + modify, items, exchange |
| billing | read orders, cancel, return, change payment | + cancel, modify, payment, return |

An example: "cancel #W1 and exchange #W2".

1. `identity` asks for an email or name + zip code and calls a lookup tool.
2. `load_profile` requests the profile. The router plans `[billing: cancel #W1, order: exchange #W2]`.
3. `billing` checks the order, asks for confirmation and cancels. The customer's "yes" goes
   straight to it, without a router call.
4. `billing` calls `hand_back(done)`; `order` starts in the same turn, with a note on what was done.

Run it: `make eval TASKS=0 AGENT=team`. The run's `settings.agent` is `opsdesk_team`, and
`turn.agent_name` in Postgres says which agent wrote each reply.

## Key concepts

> [!IMPORTANT]
> **Rules without exceptions belong in code.** Before the customer is identified, no agent holds
> a tool that reads a profile or changes anything, so no prompt can talk it into that.

> [!IMPORTANT]
> **Sticky specialist.** The plan's first step stays active across turns, until its specialist
> hands back. The state that makes this work (`TeamState`) is separate from the conversation.

> [!IMPORTANT]
> **Two loops, two owners.** The *agent loop* (model → tools → model) is owned by τ² in
> benchmark mode: each pass is one `generate_next_message` call. The graph owns only the
> *reply loop* inside one turn: keep calling the model until the reply can be sent. Mixing
> them up leads to a tool node that never runs, or to running every tool twice.

> [!IMPORTANT]
> **LangGraph basics used here.** A `StateGraph` has a typed state (`TurnState`); each
> **node** is a function that returns a partial state update; a **reducer**
> (`Annotated[int, operator.add]`) says how an update merges into the state (here: token
> counts add up across attempts instead of being overwritten); a **conditional edge**
> (`route`) picks the next node from the state. Each node run is one **super-step**, and
> the **recursion limit** caps super-steps per `invoke`. It's set to `max_attempts + 1`, so a
> routing bug fails fast instead of looping.

- **Stateless agent, stateful episode.** `BaselineAgent` keeps nothing between turns. The
  history lives in τ²'s `Tau2AgentState`, which τ² passes back on each turn. Phase 3 moves
  state into LangGraph checkpoints in Postgres.
- **The nudge is never stored.** On a retry the request gets one extra user message
  ("Your previous reply was rejected: it was empty..."). The stored history doesn't include
  it, so later turns and τ²'s replay don't see it.
- **Every attempt is paid for.** Tokens and cost add up across attempts, rejected ones
  included.

## Design decisions

Team: [ADR 0012](../adr/0012-specialist-team.md). Baseline:
[ADR 0003](../adr/0003-baseline-agent-design.md): one-turn graph, LiteLLM called
directly rather than through a LangChain chat model, nudge-and-retry, and raising
(`EmptyReplyError`) instead of a fallback text when every attempt fails.

## Pitfalls

> [!WARNING]
> **The history shows tools the agent doesn't have.** A model tends to imitate a colleague's
> earlier call. `_Agent._check` rejects names outside its own list and asks again.

> [!WARNING]
> **Item changes lock an order.** After `modify_pending_order_items` the order can't be modified
> or cancelled any more, so the order of steps across specialists matters. Only the router's
> prompt handles this.

> [!WARNING]
> **τ² aborts an episode on an empty message, or on a message with both text and tool
> calls.** Both happen with local models (the spike saw an empty reply at the write step).
> `parse_reply` drops the text in the second case and retries the first. Never return an
> `AssistantMessage` with `content=None` and no tool calls.

> [!WARNING]
> **τ²'s `agent_cost` is `None` for every text run.** Its canned greeting carries no cost,
> and one `None` makes the sum `None`. Sum `AssistantMessage.cost` yourself, counting the
> greeting as 0.

> [!WARNING]
> **τ² v2.0.0 needs `audioop-lts` on Python 3.13.** It imports `audioop` (removed in 3.13)
> even for text runs. The spike ran on 3.12, so it didn't show up there.

> [!WARNING]
> **τ²'s data isn't in the installed package.** Installed from git, τ² looks for `data/`
> next to its source and doesn't find it. Set `TAU2_DATA_DIR` to a checkout's `data/`
> folder (see `.env.example`) before running real episodes. Unit tests don't need it.

## How to observe and test it

- `make test`: the unit tests in `apps/orchestrator/tests/` use a fake completion that
  returns real `litellm.ModelResponse` objects. No Ollama or API key needed. They cover
  valid text, tool calls, text + tool calls, each kind of invalid reply, giving up, the
  recursion limit, unknown prices, and a two-turn τ² episode through the adapter.
- In a real τ² run, every agent message's `raw_data` shows `reply_attempts`,
  `reply_retries` and the `rejected` reasons. τ² also logs each LLM request and response.
- To use it in τ² from Python:
  ```python
  from orchestrator.tau2_agent import AGENT_NAME, register
  register()
  config = TextRunConfig(domain="retail", agent=AGENT_NAME,
                         llm_agent="ollama_chat/qwen3.8:27b-q4_K_M",
                         llm_args_agent={"temperature": 0.0, "timeout": 300}, ...)
  ```
