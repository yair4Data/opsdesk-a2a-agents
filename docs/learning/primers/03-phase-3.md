# Phase 3 primer: multi-agent and A2A

Read before the code. This part covers splitting one agent into several; ADK, A2A and tracing are
added with the code that uses them.

## 1. Why split an agent, and what it costs

One agent sees every tool and every rule on every call. More to choose from means more ways to
choose wrong. A **specialist** sees a few tools and only the rules for them.

| You gain | You pay |
|---|---|
| Fewer tools and rules per decision | Extra model calls to route and hand over |
| Least privilege: a narrow agent can do less harm | Context lost at a hand-off |
| Each agent can be changed, tested and deployed alone | Misrouting, loops: failures one agent can't have |

> [!IMPORTANT]
> **Multi-agent isn't automatically better.** It helps when tools and instructions overload one
> context. If one agent already copes, the split only adds cost. Measure both.

## 2. Who talks to the customer?

| Pattern | How | Weak spot |
|---|---|---|
| **Supervisor** | Specialists report to a supervisor, which answers | Twice the calls; details change in the retelling |
| **Hand-off** | The active agent talks to the customer directly | Someone has to decide when to switch |
| **Agent as a tool** | One agent calls another like a function | No multi-turn exchange with the customer |

This repo uses hand-off with a router that plans. The active specialist stays active, so a plain
"yes" goes to the agent that asked the question.

## 3. Context engineering

For each agent, decide what goes into its context:

- **Tools:** only its own.
- **Instructions:** only the rules for its actions.
- **History:** the whole conversation, or a summary? A summary is shorter, but may drop the
  customer's confirmation or a payment method.
- **Working state** (plan, notes): in the prompt, not in the conversation.

> [!IMPORTANT]
> **Put guarantees in code and judgement in the model.** "Identify the customer first" has no
> exceptions, so the graph enforces it: before that, no agent holds a tool that could break the
> rule. "Which specialist fits this request?" is judgement, so a model decides.

## 4. LangGraph: subgraphs and conditional edges

- A **subgraph** is a compiled graph used inside a node of another graph. If the two have
  different states, the node translates. Here each agent node runs the baseline's reply graph.
- A **conditional edge** picks the next node from the state. One function, `_next`, holds all the
  routing rules, and every node uses it.
- A **reducer** says how updates merge: `notes` are appended, `plan` is replaced.

> [!WARNING]
> **Agents can hand a request back and forth forever.** Bound it, and decide what happens at the
> bound. Here the router loses its `plan` tool, so all it can do is answer or transfer. The
> recursion limit is only the safety net behind that.

**Official reading:** [LangGraph multi-agent](https://docs.langchain.com/oss/python/langchain/multi-agent),
[LangGraph subgraphs](https://docs.langchain.com/oss/python/langgraph/use-subgraphs).
