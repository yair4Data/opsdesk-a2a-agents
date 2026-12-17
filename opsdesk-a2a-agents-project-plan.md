# OpsDesk A2A Agents: project and learning plan

A multi-agent customer-operations platform, built across two frameworks, with production-grade MCP servers, guardrails and a trajectory eval pipeline. Benchmarked on τ²-bench and run entirely on a local Kubernetes cluster.

**This plan has three goals:**
1. **Ship** a project that showcases the skills target employers ask for.
2. **Learn** each technology well enough to explain it to a skeptical senior engineer, not just to have used it.
3. **Build reusable blocks:** each capability (evals, MCP server kit, guardrails, resilience, retrieval, telemetry, A2A bridge) is a separate package you can move into a new system with minimal changes (see "Building blocks" in section 5).

How to read the highlighted boxes (they render as coloured callouts on GitHub):

> [!IMPORTANT]
> **Must know.** Core concepts you should be able to explain without notes. Expect interview questions on these.

> [!WARNING]
> **Pitfall.** Mistakes people commonly make, and how to avoid them.

> [!TIP]
> **Learning tip.** How to get the most understanding out of a step.

> [!NOTE]
> **Interview angle.** How this step turns into an interview answer.

---

## 1. Repo name

**`opsdesk-a2a-agents`** (chosen)

- "opsdesk" = a customer-operations desk (keep the **s**: "ops desk" reads naturally, "opdesk" doesn't).
- "a2a" signals the cross-framework agent-to-agent angle right in the name, which few portfolios have.
- "agents" makes it searchable.

GitHub description: *"Multi-agent customer-ops platform: LangGraph + Google ADK over A2A, stateless OAuth-protected MCP servers on k8s, gRPC services, guardrails, and a trajectory eval pipeline on τ²-bench."*

Topics: `ai-agents`, `multi-agent`, `a2a`, `langgraph`, `google-adk`, `mcp`, `rag`, `llm-evaluation`, `kubernetes`, `grpc`.

---

## 2. How to learn with this plan

### The approach: AI builds, you own the understanding

Claude Code writes the code. The learning comes from what each piece of work leaves behind (documentation) and from checkpoints you have to pass before moving on (learning gates).

### The loop (repeat in every phase)

1. **Primer:** before building, Claude Code writes a short primer for the phase's "Learn first" topics, based on the official docs and specs. Read it, plus the official pages it links to.
2. **Build:** Claude Code implements the phase checklist with you.
3. **Document:** every component gets a doc in `docs/components/`, written as it's built (see "Documentation rules" below). Important concepts are highlighted with the same callout boxes this plan uses.
4. **Explore:** poke at the running system with the "Explore" exercises (raw `curl` calls, `grpcurl`, decoding a token, reading a trace), so you see what the frameworks do underneath.
5. **Measure:** add a row or metric to the results.
6. **Learning gate:** write the phase's learning note, then run `/learning-gate <phase>`. Don't start the next phase until the gate passes.

> [!IMPORTANT]
> **What a learning gate is.** A Claude Code skill in the repo (`.claude/skills/learning-gate/`, built on day 1) that:
> 1. checks the phase's component docs and learning note exist and are complete;
> 2. asks you 5–8 questions: the phase's questions from this plan, plus "what happens if..." questions about the actual code (e.g. "the auth server is down: what does the MCP server return, and where in the code?");
> 3. grades your answers and lists the gaps;
> 4. records the result in `docs/learning/gates.md` (date, phase, score, gaps, what you re-studied).
>
> **Pass rule:** every question answered adequately. For each gap, read the relevant doc, then re-take only the failed questions. The gates log also shows how you learn, which is worth pointing to in an interview.

### Documentation rules

- **Component docs:** each block and app has `docs/components/<name>.md` covering: what it does; how it works (a request flow or diagram); key concepts; design decisions and the alternatives rejected; pitfalls; how to observe and test it. Block READMEs link to these.
- **Highlights:** must-know concepts go in `> [!IMPORTANT]` boxes, pitfalls in `> [!WARNING]`, so you can skim a doc for what matters most.
- **PR descriptions:** every PR includes "What to understand here" (3–5 bullets) and "Concepts introduced" (with links to the docs).
- **Glossary:** the first time a new term appears (audience claim, pass^k, RRF, circuit breaker...), it's added to `docs/learning/glossary.md` with a one-line definition and a link to where it's used.
- **ADRs:** one per significant decision, in `docs/adr/` (context → decision → consequences).

### `CLAUDE.md` documentation section (put this in the repo)

```markdown
## Documentation and learning (the owner uses this project to learn)
- After implementing or changing a component, update docs/components/<name>.md:
  what it does, how it works (flow), key concepts, design decisions + alternatives,
  pitfalls, how to observe/test it. Mark must-know concepts with > [!IMPORTANT]
  and pitfalls with > [!WARNING].
- Every PR description ends with "What to understand here" (3-5 bullets) and
  "Concepts introduced" (linked to docs).
- Add every new term to docs/learning/glossary.md the first time it appears.
- Before starting a new phase, check docs/learning/gates.md: if the previous
  phase's gate hasn't passed, remind me and offer to run /learning-gate.
- When I ask "why", explain the concept before showing code.
```

### Learning-note template (`docs/learning/NN-topic.md`)

```markdown
# <Topic>
## In one sentence
## How it works (my own words, plus a sketch if useful)
## What surprised me / what I got wrong at first
## Trade-offs and alternatives
## How it shows up in this repo (file links)
## Interview questions I can now answer
```

These notes are a second showcase: a public `docs/learning/` folder (notes, glossary, gates log) shows depth and how you learn.

### Links to the Python study plan
| Study-plan chapter | Used in |
|---|---|
| 4: OOP, Protocols, DI | Phase 2 (service interfaces), Phase 3 (agent interfaces) |
| 5: Typing and Pydantic | Every phase: tool schemas, structured outputs, config |
| 6: Errors and context managers | Phase 2 (gRPC errors), Phase 4 (circuit breakers) |
| 8: Concurrency | Phase 1 (parallel eval runs), Phase 2 (async servers) |
| 11: LLM engineering patterns | Phases 1, 3 and 5 |
| 13: FastAPI | Phase 2 (Agent API) |
| 14: Testing | Every phase, especially fakes for LLM calls |

---

## 3. Goals and success criteria

**Ship criteria:**
- [ ] `make up` brings up the whole system on a fresh laptop in under 10 minutes.
- [ ] `make eval` reproduces the published results table.
- [ ] The README has an ablation table with at least 5 configurations and real numbers.
- [ ] CI runs unit tests, an integration test on a kind cluster, and an eval smoke subset on every PR.
- [ ] Each target requirement maps to a specific folder or file (section 13).
- [ ] There's a 2–3 minute demo video and a Medium post.

**Learning criteria:**
- [ ] A component doc for every block and app in `docs/components/`.
- [ ] One learning note per phase in `docs/learning/`, plus the glossary.
- [ ] Every phase's learning gate passed and logged in `docs/learning/gates.md`.
- [ ] You can draw the full architecture on a whiteboard from memory and defend each choice.

**Non-goals:** a UI beyond a minimal chat page, more than two agent frameworks, a live cloud deployment.

---

## 4. Prerequisites

### Machine
- 16 GB RAM recommended (8 GB works if you trim the observability stack).
- Docker Desktop or Colima/OrbStack (macOS), or Docker Engine (Linux).

### Tools to install
| Tool | Purpose |
|---|---|
| `uv` | Python packaging, workspace and lockfile |
| Python 3.12+ (3.13 if all dependencies support it, to match the study plan) | Runtime |
| `kind` (or `k3d`) | Local Kubernetes |
| `kubectl`, `helm`, `k9s` | Cluster management; `k9s` makes it much easier to see what's happening |
| `buf` | Protobuf linting and gRPC code generation |
| `grpcurl` | Calling gRPC services by hand (learning and debugging) |
| `k6` or `locust` | Load testing |
| `gh` | GitHub CLI |
| `pre-commit` | Local hooks |
| Claude Code | Daily driver, plus the repo plugin you build (phase 5) |

### Accounts and keys
- None required. Every model role runs locally through Ollama at no cost ([ADR 0001](docs/adr/0001-local-models-and-tau-bench-2.md)). A hosted-model API key is optional, for anyone who wants to point a role at a hosted model.
- **Budget rule:** if you configure a hosted model, set a monthly spend limit in its provider console before the first eval run.

---

## 5. Architecture

```mermaid
flowchart TB
    U[τ²-bench user simulator<br/>or chat UI] --> GW[Agent API<br/>FastAPI, REST + SSE]
    GW --> ORCH[Orchestrator<br/>LangGraph]
    ORCH -- A2A --> BILL[Billing / refunds agent<br/>Google ADK]
    ORCH --> SPEC[Account + order agents<br/>LangGraph subgraphs]
    ORCH --> RAG[Policy + KB retrieval<br/>Qdrant / pgvector + reranker]
    SPEC -- MCP + OAuth --> MCP1[Orders MCP server]
    BILL -- MCP + OAuth --> MCP2[Billing MCP server]
    MCP1 -- gRPC --> DOM[Domain service<br/>gRPC, wraps τ² domain state]
    MCP2 -- gRPC --> DOM
    GUARD[Guardrails layer<br/>PII, policy check, injection filter] -.-> ORCH
    AUTH[Auth server<br/>Keycloak or similar] -.-> MCP1
    AUTH -.-> MCP2
    ORCH --> TRACE[OpenTelemetry traces]
    TRACE --> STORE[(Postgres<br/>trajectories + audit log)]
    STORE --> EVAL[Eval pipeline<br/>ground truth, pass^k, judge]
```

**Key design decisions (each gets an ADR in `docs/adr/`):**
1. LangGraph for orchestration: explicit state machine, checkpointing, human-in-the-loop interrupts.
2. ADK for one specialist, connected over A2A, to prove agents from different frameworks can work together.
3. Stateless MCP servers (current spec) behind a plain Kubernetes Service, with no sticky sessions.
4. MCP servers as OAuth 2.1 resource servers, with per-agent scopes (least privilege).
5. gRPC between internal services, REST/SSE at the edge, MCP only at the agent↔tool boundary.
6. Idempotency keys on every write tool.
7. Postgres as the single store for trajectories, the audit log and checkpoints. Qdrant or pgvector for vectors (record the choice in an ADR).

> [!IMPORTANT]
> **The three protocols and what each one is for.** You must be able to explain this clearly:
> - **MCP:** how an agent reaches *tools and data*. The server exposes capabilities, and the model decides when to call them.
> - **A2A:** how an agent reaches *another agent* as a peer. That agent has its own reasoning, its own tools, and tasks that can run for a long time.
> - **gRPC:** how *services* talk to each other. Typed contracts, efficient binary encoding, no LLM involved.
>
> A common interview question: "Why not just expose the billing agent as an MCP tool?" Answer: you could, but then it's treated as a single function call. A2A treats it as an independent agent, with task state, multi-turn exchanges, a separate owner and team, and possibly a different framework or vendor.

### Building blocks (portable by design)

The system is built from **independent packages** (the blocks), plus thin **apps** that wire them together for this domain. The goal: copy or `pip install` a block into a different system, write a small adapter, and it works.

**The design rule: ports and adapters (hexagonal architecture).**
- Each block's **core** depends only on interfaces (`typing.Protocol`) and plain Pydantic models that the block defines itself.
- Anything specific to a framework, vendor or domain (LangGraph, ADK, a particular LLM provider, Postgres, τ²-bench, Keycloak) lives in an **adapter** module, behind one of those interfaces.
- Blocks never import each other's internals and never import an app. The one shared dependency is `opsdesk-contracts`, which holds only interfaces and data models.
- Configuration comes in through Pydantic Settings objects passed in at construction time. No global state, no hidden environment-variable reads deep inside a block.

**The blocks:**

| Package | What it does | Core depends on | Adapters included |
|---|---|---|---|
| `opsdesk-contracts` | Shared interfaces (`LLMClient`, `ToolExecutor`, `TrajectoryStore`, `TokenValidator`...) and data models (`Trajectory`, `ToolCall`, `Score`) | Pydantic only | - |
| `agent-evals` | Eval runner, scorers (ground truth, pass^k, tool precision), LLM judge + calibration, regression gate | contracts | Postgres store, τ²-bench task source, JSONL store for tests |
| `mcp-server-kit` | Base for stateless MCP servers: OAuth resource-server middleware, scope checks, idempotency, audit hook, health endpoints | contracts | Keycloak/JWKS validator, Postgres idempotency store |
| `agent-guardrails` | PII redaction, pre-action policy checker, tool-output injection filter | contracts | LLM-based checker, rule-based checker |
| `resilience` | Retries with backoff + jitter, circuit breaker, deadline budgets | standard library only | gRPC and httpx wrappers |
| `agent-telemetry` | OpenTelemetry setup, span naming conventions for agents and tools, `traceparent` passing | OpenTelemetry API | LangGraph, ADK, MCP, gRPC instrumentation |
| `hybrid-retrieval` | Chunking, BM25 + dense search, RRF fusion, reranking, retrieval metrics | contracts | Qdrant, pgvector, embedding providers |
| `a2a-bridge` | Expose any agent as an A2A server; call A2A agents from LangGraph as a node or tool | contracts + A2A SDK | LangGraph adapter, ADK adapter |

**Apps (domain-specific wiring, not meant to be reused):** `apps/domain_service`, `apps/mcp_orders`, `apps/mcp_billing`, `apps/orchestrator`, `apps/billing_agent`, `apps/agent_api`. Each app should be mostly configuration plus a small amount of glue code. If an app file grows past a few hundred lines, part of it probably belongs in a block.

**Enforcing the boundaries:**
- `import-linter` contracts in CI, e.g. "`agent_evals.core` must not import `langgraph`, `google.adk` or `tau2`" and "no package imports from `apps`". A boundary that isn't checked in CI will erode over time.
- Each block has its own `README.md` (purpose, interfaces, a 10-line usage example), its own tests that run without Docker or API keys (fakes for every adapter), and its own version number in its `pyproject.toml`.
- Each block also has a `PORTING.md`: which interfaces a new system must implement, which settings it needs, and a list of known coupling.

> [!IMPORTANT]
> **Dependency inversion is what makes the blocks portable.** The eval scorer doesn't know about Postgres; it asks for "something that implements `TrajectoryStore`". To move it to a new system that uses DynamoDB, you write one adapter class and nothing else changes. This is the "D" in SOLID and chapter 4 of your Python study plan, applied for real. Expect to be asked how you'd design a component to be reusable.

> [!WARNING]
> **Don't abstract too early.** Write the first version directly, then extract an interface once you have a second implementation or a test fake that needs it (the "rule of two"). Interfaces invented up front tend to have the wrong shape. The phases below mark when each block gets extracted.

> [!TIP]
> **Check portability with a second domain.** In phase 6 you move two blocks into a small, unrelated app (e.g. a library-loans agent with three tools) and count the lines of adapter code you had to write. That number is your evidence of portability, and a good line for the README.

---

## 6. Repo structure

```
opsdesk-a2a-agents/
├── README.md                  # pitch, architecture, results table, quickstart
├── CLAUDE.md                  # repo conventions + learning mode (section 2)
├── LICENSE                    # MIT
├── Makefile                   # up, down, test, eval, eval-smoke, load-test, chaos
├── pyproject.toml             # uv workspace root
├── uv.lock
├── .env.example               # every variable, no real values
├── .pre-commit-config.yaml    # ruff, mypy, gitleaks, buf lint
├── .importlinter              # block boundary rules, checked in CI
├── .github/workflows/
│   ├── ci.yml                 # lint, type-check, import-linter, unit tests per package
│   ├── integration.yml        # kind cluster + helm install + smoke tests
│   └── eval-gate.yml          # eval smoke subset, fails on regression
├── proto/opsdesk/v1/domain.proto
├── packages/                  # REUSABLE BLOCKS: each one is its own uv workspace member
│   ├── opsdesk-contracts/     # interfaces (Protocols) + Pydantic models only
│   ├── agent-evals/
│   │   ├── src/agent_evals/
│   │   │   ├── core/          # runner, scorers, judge: no framework imports
│   │   │   └── adapters/      # postgres_store.py, tau2_source.py, jsonl_store.py
│   │   ├── tests/             # run with fakes, no Docker, no API keys
│   │   ├── README.md
│   │   ├── PORTING.md
│   │   └── pyproject.toml     # its own version
│   ├── mcp-server-kit/        # stateless MCP base, OAuth middleware, idempotency, audit
│   ├── agent-guardrails/      # PII, policy checker, injection filter
│   ├── resilience/            # retry + jitter, circuit breaker, deadlines
│   ├── agent-telemetry/       # OTel setup + framework instrumentation adapters
│   ├── hybrid-retrieval/      # chunking, BM25 + dense, RRF, rerank, metrics
│   └── a2a-bridge/            # expose/call agents over A2A; LangGraph + ADK adapters
├── apps/                      # DOMAIN WIRING: config + glue, not meant for reuse
│   ├── domain_service/        # gRPC service wrapping τ² domain DB + tools
│   ├── mcp_orders/            # built on mcp-server-kit
│   ├── mcp_billing/           # built on mcp-server-kit
│   ├── agent_api/             # FastAPI edge: REST + SSE
│   ├── orchestrator/          # LangGraph graph for this domain
│   └── billing_agent/         # ADK agent, exposed via a2a-bridge
├── evals/                     # domain eval assets (data, not code)
│   ├── judge_calibration/     # hand-labelled set + agreement report
│   ├── injection_suite/       # adversarial tasks
│   └── reports/               # generated tables, committed per release
├── examples/
│   └── library_loans/         # phase 6 portability proof: a second, unrelated domain
├── deploy/
│   ├── kind/cluster.yaml
│   ├── helm/opsdesk/          # umbrella chart, values-local.yaml, values-eks.yaml
│   └── terraform/eks/         # optional, never applied by default
├── loadtest/
├── chaos/
├── scratch/                   # explore exercises (raw agent loop, raw MCP calls...)
├── .claude/                   # Claude Code plugin: skills, hooks, subagents
└── docs/
    ├── adr/                   # 0001-langgraph-orchestrator.md, ...
    ├── components/            # one doc per block/app: how it works, concepts, pitfalls
    ├── learning/              # learning notes, glossary.md, gates.md
    ├── architecture.md
    ├── evals.md
    ├── security.md
    └── results.md
```

> [!TIP]
> Keep `scratch/` in the repo. The explore exercises show that you understand the layers underneath the frameworks, and they're useful to walk through in an interview.

---

## 7. Phase 0 (day 1): create and set up the repository

**Learn first:** uv workspaces and lockfiles; what pre-commit hooks do; GitHub branch protection.

1. [x] **Create the repo**
   ```bash
   gh repo create opsdesk-a2a-agents --public --license mit \
     --description "Multi-agent customer-ops platform: LangGraph + ADK over A2A, MCP on k8s, evals on τ²-bench"
   gh repo clone opsdesk-a2a-agents && cd opsdesk-a2a-agents
   ```
2. [x] **Python workspace**
   ```bash
   uv init --package
   uv add --dev ruff mypy pytest pytest-asyncio pytest-cov pre-commit
   ```
   Set up a uv workspace with one member per folder under `packages/` and `apps/`. Start with just `opsdesk-contracts` and one app; add the other packages as each phase extracts them.
3. [x] **Quality gates:** `ruff` (lint + format), `mypy --strict` on `packages/`, `pytest` with coverage, `import-linter` for block boundaries, `gitleaks` in pre-commit. (`buf lint` is added in phase 2, with the first proto.)
4. [x] **Secrets hygiene from the first commit:** `.env` in `.gitignore`, `.env.example` committed, Kubernetes Secrets created from `.env` by `make up`, never written into Helm values.
5. [ ] **GitHub settings:** protect `main` (PRs required, CI must pass), turn on Dependabot and secret scanning, add the LLM key as an Actions secret for the eval gate only.
6. [x] **Progress tracking:** the checkboxes in this plan are the single source of truth. Tick an item in the same PR that finishes it (rule in `CLAUDE.md`); a phase is done when all its boxes, learning notes included, are ticked and its gate has passed.
7. [x] **CLAUDE.md:** structure, commands, conventions, "never commit secrets", "every new tool needs a unit test + an eval case", plus the documentation section from section 2.
8. [x] **Learning-gate skill:** create `.claude/skills/learning-gate/` on day 1, along with `docs/learning/gates.md`, `glossary.md` and the `docs/components/` folder, so the documentation habit starts with the first commit.
9. [x] **Makefile skeleton:** `up`, `down`, `test`, `lint`, `eval-smoke`, `eval-full`, `load-test`, `chaos`.

> [!WARNING]
> **Secrets leak through history.** A key committed once and deleted in the next commit is still in git history and must be rotated. That's why gitleaks runs *before* the commit, not just in CI.

---

## 8. Phases

### Phase 1 (week 1): agent loop, baseline and eval harness

**Learn first**
- How tool calling works at the API level: the model returns a tool-call request, your code executes it, and you send the result back.
- τ²-bench: read the paper's overview and the repo README. Focus on the simulated user, domain policies, how success is judged, and pass^k.
- Basic statistics for evals: why 50 tasks give a wide margin of error.

**🔍 Explore (in `scratch/`):** have Claude Code write a raw agent loop with the provider SDK in about 100 lines, no framework: messages list → model call → if tool calls, execute and append the results → repeat until a final answer or a step limit. Step through it in a debugger, then compare it with what LangGraph does for you.

**Build**
- [x] **Spike (1 day): read τ²-bench's agent interface and evaluator.** Decide how your system plugs in:
  - *Option A, benchmark mode:* a custom τ² agent class forwards each turn to your Agent API, and τ² executes the tools. Scores are comparable to the leaderboard.
  - *Option B, platform mode:* your gRPC domain service holds τ²'s domain state and tool implementations. Your MCP servers call it, and at the end of an episode you convert the conversation (tool calls and results) to τ²'s message format and score it with τ²'s evaluator, which replays it ([ADR 0002](docs/adr/0002-tau2-integration.md)).
  - Plan: A in week 1, B in week 2. Keep both, and check that their results agree.
- [x] Single-agent LangGraph baseline (one agent, all tools, policy in the system prompt). Plugged into τ² as a `HalfDuplexAgent` registered with an agent factory. It never returns an empty message: an empty or malformed model reply is retried a bounded number of times, and the retries are counted per episode ([ADR 0002](docs/adr/0002-tau2-integration.md)).
- [ ] Eval runner: N tasks × k trials, run concurrently with a concurrency limit (asyncio semaphore), with every trajectory stored in Postgres. Enforces a per-run cost cap (section 10): once spend passes it, no new episodes start and the run is marked as stopped on budget. Per [ADR 0002](docs/adr/0002-tau2-integration.md):
  - Drives τ² through its Python API (`build_text_orchestrator` + `run_simulation`), not the `tau2 run` CLI.
  - Points every LLM role at the configured model, including the NL-assertion judge, which has no CLI flag (override `DEFAULT_LLM_NL_ASSERTIONS`), and records each role's model in `eval_run`. A unit test checks the judge override took effect.
  - A timeout on every model call and a wall-clock timeout per episode (τ² has neither by default).
  - An aborted episode (timeout, crash) is recorded as an error, not as a failed task, and is reported separately from pass^k.
- [ ] Scorers v1: task success, pass^1 and pass^k, tokens, cost, latency.
- [ ] Postgres schema v1 (section 9).
- [ ] `make eval-smoke`: 10 fixed retail tasks, k=1, on the main local model (Qwen3.8 27B, [ADR 0001](docs/adr/0001-local-models-and-tau-bench-2.md)). About 12 minutes per episode, so roughly 2 hours one at a time: run it locally, in the background or overnight. CI can't run it (no GPU); the CI eval gate (phase 5) uses the small model or recorded responses.
- [ ] 🧱 **Extract `agent-evals`:** once you have two stores (Postgres + an in-memory fake for tests), define the `TrajectoryStore` and `TaskSource` interfaces in `opsdesk-contracts`. Move τ²-bench-specific code into `adapters/tau2_source.py`. Add an import-linter rule: `agent_evals.core` must not import `tau2`, `langgraph` or `psycopg`.
- [ ] 📝 Learning notes: `01-agent-loop.md`, `02-evaluating-agents.md`.

> [!IMPORTANT]
> **pass@k vs pass^k.** pass@k = solved in *at least one* of k tries (useful for code generation, where you can check and pick). pass^k = solved in *all* k tries, which measures **reliability**. A customer-service agent that refunds correctly 3 times out of 4 isn't good enough for production, which is why τ-bench reports pass^k. Expect pass^k to fall sharply as k grows. Explaining why is a strong interview answer.

> [!IMPORTANT]
> **Evals are noisy measurements.** On 50 tasks, a 5-point difference between two configs can be pure noise. Run several trials, report confidence intervals or at least the spread, and keep everything fixed except the one variable you're testing (model, prompt, user-simulator model, temperature).

> [!WARNING]
> **Changing the user-simulator model changes your scores.** In τ²-bench, the simulated customer is also an LLM. Fix its model and settings for every comparison, and record them in the `eval_run` table.

> [!NOTE]
> Interview question: *"How do you know your agent got better?"* Your answer: a fixed task set, ground-truth state checks, pass^k for reliability, repeated trials, and a CI gate. Then show the table.

**🚦 Learning gate** (component docs and learning note done first, then run `/learning-gate`; these questions are included)
1. Draw the agent loop. Where can it loop forever, and how do you stop it?
2. What exactly does τ²-bench compare to decide success?
3. Why is pass^4 lower than pass^1? What does a big gap tell you about the agent?
4. With 50 tasks, roughly what's the margin of error on a 70% success rate?

---

### Phase 2 (week 2): gRPC, MCP, OAuth, Kubernetes

**Learn first**
- **Protobuf and gRPC:** messages, services, unary vs streaming RPCs, deadlines, status codes, and why you never reuse a field number.
- **MCP spec:** the three server capabilities (tools, resources, prompts), JSON-RPC messages, the Streamable HTTP transport, and the stateless design in the current spec.
- **OAuth 2.1 for MCP:** client, authorization server and resource server roles; access tokens, audience and scopes; Protected Resource Metadata.
- **Kubernetes basics:** Pod, Deployment, Service, readiness vs liveness probes, resource requests and limits, HPA.

**🔍 Explore (in `scratch/`):**
- Call your gRPC service with `grpcurl`, including one call that exceeds its deadline.
- Call your MCP server with raw `curl` JSON-RPC requests (list tools, call a tool, call without a token), so you see the protocol the SDK hides.
- Decode a JWT from your auth server and check its `aud`, `scope` and `exp` claims yourself.

**Build**
- [ ] `proto/opsdesk/v1/domain.proto`: read and write RPCs for orders, accounts and billing. Generate code with `buf`.
- [ ] Domain gRPC service with health checks, deadlines on every call and mapped status codes. It wraps τ²'s own retail tool implementations and data rather than reimplementing them, because τ² scores by strict replay and needs identical tool outputs ([ADR 0002](docs/adr/0002-tau2-integration.md)).
- [ ] Two MCP servers on the current spec over Streamable HTTP, stateless.
- [ ] Idempotency keys on write tools, stored in Postgres, returning the original result on retry.
- [ ] Local auth server (Keycloak in the cluster).
- [ ] Token validation middleware in the MCP servers: signature, audience, expiry, scopes. Plus Protected Resource Metadata.
- [ ] Per-agent scopes: `orders:read`, `orders:write`, `billing:refund`, and so on.
- [ ] Helm umbrella chart: Deployments, Services, HPA, probes, limits, Secrets from `.env`.
- [ ] `make up`: kind cluster → build images → load into kind → helm install → seed data.
- [ ] Switch the eval runner to platform mode (Option B) and confirm its scores match benchmark mode.
- [ ] 🧱 **Extract `mcp-server-kit`:** the second MCP server is the moment to do this. Whatever both servers share (token validation, scope decorator, idempotency, audit hook, health endpoints) moves into the kit, behind `TokenValidator` and `IdempotencyStore` interfaces. Each app server should end up as mostly tool definitions.
- [ ] 🧱 **Start `resilience`:** deadlines and retry helpers used by the gRPC client (standard library only, no project imports).
- [ ] 📝 Learning notes: `03-grpc.md`, `04-mcp-and-oauth.md`, `05-kubernetes-basics.md`.

> [!IMPORTANT]
> **Why stateless matters.** If a server keeps per-client session state in memory, the load balancer has to send that client back to the same replica every time (sticky sessions). If that replica dies, the session is lost. A stateless server keeps state elsewhere (the database, or in the request itself), so any replica can serve any request, and scaling up or replacing pods is easy. Learn this pattern well; it applies far beyond MCP.

> [!IMPORTANT]
> **Idempotency.** Networks fail *after* the server has done the work but *before* the client hears back, so the client retries. Without an idempotency key, the customer gets refunded twice. With one, the server sees the same key, skips the work and returns the stored result. "At-least-once delivery + idempotent handlers = effectively once" is a core distributed-systems idea.

> [!WARNING]
> **Audience checks.** An MCP server that accepts any valid token from your auth server, without checking the token was issued *for it* (the `aud` claim), lets a token meant for one service be replayed against another. Always check the audience.

> [!WARNING]
> **Readiness vs liveness.** If liveness checks a dependency (like the database), a database outage makes Kubernetes restart every pod in a loop. Liveness = "is this process stuck?" Readiness = "can I take traffic right now?"

> [!NOTE]
> Interview question: *"When would you use gRPC vs REST vs MCP?"* Answer with your actual architecture: gRPC inside (typed contracts, performance), REST/SSE at the edge (any client, streaming to browsers), MCP at the agent↔tool boundary (models discover and call tools in a standard way).

**🚦 Learning gate** (component docs and learning note done first, then run `/learning-gate`; these questions are included)
1. What happens to old clients if you rename a protobuf field? What if you change its number?
2. Walk through the OAuth flow from the agent getting a token to the MCP server accepting the call.
3. Why can a stateless MCP server sit behind a plain round-robin load balancer?
4. A refund call times out on the client side. Did the refund happen? How does your design make the retry safe?
5. What does the HPA scale on, and what are the risks of scaling on CPU for an I/O-bound service?

---

### Phase 3 (week 3): multi-agent and A2A

**Learn first**
- **LangGraph:** state and reducers, nodes and edges, subgraphs, checkpointers, interrupts (human-in-the-loop).
- **Google ADK:** agents, tools, runners, sessions and state.
- **A2A:** Agent Card (capability discovery), tasks and their lifecycle, messages and artifacts, streaming updates.
- **Context engineering:** why each agent gets a narrow set of tools and instructions.
- **OpenTelemetry:** traces and spans, and how trace context passes between services (the W3C `traceparent` header).

**🔍 Explore (in `scratch/`):** fetch the ADK agent's Agent Card with `curl`, then send one A2A task request by hand and follow its status.

**Build**
- [ ] Split the work: an orchestrator (router + planner), account/order specialists (LangGraph subgraphs) and a billing specialist.
- [ ] Billing specialist in **Google ADK**, exposed as an A2A server with an Agent Card.
- [ ] Orchestrator calls it as an A2A client (official A2A Python SDK).
- [ ] Context design: each specialist sees only its own tools and its slice of the policy. Document it in an ADR.
- [ ] LangGraph checkpointing in Postgres, so a conversation resumes after a pod restart.
- [ ] Human-in-the-loop interrupt for refunds above a threshold.
- [ ] Tracing: one trace per episode across orchestrator → A2A → MCP → gRPC.
- [ ] 🧱 **Extract `a2a-bridge`:** a generic "expose an agent over A2A" server, with an ADK adapter and a LangGraph adapter, plus an A2A client usable as a LangGraph node. Test: expose a *LangGraph* agent through the same bridge, with no changes to the bridge core.
- [ ] 🧱 **Extract `agent-telemetry`:** the OTel setup and span conventions, with one small instrumentation adapter per framework or protocol.
- [ ] 📝 Learning notes: `06-langgraph-vs-adk.md`, `07-a2a.md`, `08-tracing-agents.md`.

> [!IMPORTANT]
> **Multi-agent isn't automatically better.** Splitting into agents adds hand-offs, latency, tokens and new ways to fail (lost context, wrong routing). It helps when each agent's tools and instructions would otherwise overload one context. Your ablation table is the evidence either way, so report it honestly, even if a single agent wins.

> [!TIP]
> Build the same small feature in both LangGraph and ADK, and write down the differences in your learning note: how state is handled, how tools are defined, how each framework controls the flow. "I've used both and here's when I'd choose each" is a strong position in an interview.

> [!WARNING]
> **Trace context gets lost at protocol boundaries.** If you don't pass `traceparent` through the A2A and MCP calls, you get several disconnected traces instead of one end-to-end trace. Check this early in your trace viewer.

> [!NOTE]
> Interview question: *"Design a multi-agent system for X."* You now have a real reference design, with measured trade-offs, to adapt live.

**🚦 Learning gate** (component docs and learning note done first, then run `/learning-gate`; these questions are included)
1. What does a LangGraph checkpointer store, and when is it written?
2. What's in an Agent Card, and why does discovery matter across organisations?
3. Describe an A2A task's lifecycle from submission to completion.
4. When would you merge two agents back into one?
5. How does a trace ID get from the orchestrator to the gRPC domain service?

---

### Phase 4 (week 4): guardrails, security, hardening

**Learn first**
- **Prompt injection:** direct (the user types it) vs indirect (it arrives inside data the agent reads).
- **The "lethal trifecta"** (Simon Willison's framing): private data + untrusted content + a way to send data out = the conditions for exfiltration.
- **Defence in depth:** why no single filter is enough.
- **Resilience patterns:** timeouts and deadline budgets, retries with exponential backoff and jitter, circuit breakers, bulkheads.

**🔍 Explore:** with Claude Code's help, craft 5 injection attacks against your own system *before* adding any defences, run them, and record which ones work. That's your "before" number, and seeing an attack succeed teaches more than reading about it.

**Build**
- [ ] Guardrails library:
  - PII redaction on logs and traces
  - a policy checker that runs before any write tool (rules + LLM check, both logged)
  - an injection filter on tool outputs
- [ ] Injection suite: at least 30 adversarial tasks (instructions planted in data, requests to skip policy, scope escalation).
- [ ] Audit log: an append-only table of every tool call (agent identity, token subject, scope, arguments hash, result).
- [ ] Least-privilege test: prove the account agent *cannot* issue a refund, even if prompted to.
- [ ] Retry with backoff + jitter and a circuit breaker around MCP and gRPC calls.
- [ ] Chaos tests: kill a pod mid-conversation; add 2 s latency to an MCP server; retry a refund and confirm no double charge.
- [ ] `docs/security.md`: threat model, scopes matrix, what the audit log captures.
- [ ] 🧱 **Extract `agent-guardrails`:** each check implements one `Guardrail` interface (`check(input) -> Verdict`), so a new system can pick and combine checks. Policy rules are loaded from config, not hard-coded for this domain.
- [ ] 🧱 **Finish `resilience`:** add the circuit breaker, plus httpx and gRPC wrappers as adapters.
- [ ] 📝 Learning notes: `09-agent-security.md`, `10-resilience-patterns.md`.

> [!IMPORTANT]
> **Enforce permissions with infrastructure, not prompts.** "You must never issue refunds" in a prompt is a request the model can be talked out of. A token without the `billing:refund` scope is a rule the server enforces no matter what the model says. Guardrails in prompts reduce how often problems happen; scopes and server-side checks set the hard limit.

> [!IMPORTANT]
> **Treat tool outputs as untrusted.** A product review, a support ticket or a web page the agent reads can contain instructions. The model can't reliably tell data from instructions, so assume anything it reads might try to steer it, and limit what it can do afterwards.

> [!WARNING]
> **Retries without jitter cause retry storms.** When a service recovers, every client retrying at exactly the same intervals hits it at once and can knock it over again. Add random jitter, and cap the total retry time inside the request's deadline.

> [!NOTE]
> Interview question: *"How do you secure an agent that can take actions?"* Answer in layers: identity and scopes → server-side policy checks → input/output filters → human approval for high-risk actions → audit log → injection test suite with a measured success rate.

**🚦 Learning gate** (component docs and learning note done first, then run `/learning-gate`; these questions are included)
1. Give an example of indirect injection against this system and explain how each layer limits the damage.
2. Why does a prompt-level rule fail where a missing scope doesn't?
3. Explain a circuit breaker's three states and when it changes between them.
4. What should and shouldn't go into an audit log (think PII)?

---

### Phase 5 (week 5): retrieval, coding-agent tooling, CI gate

**Learn first**
- **Embeddings:** what similarity actually measures; chunking strategies and their trade-offs.
- **Search:** BM25 (keyword) vs dense (embedding) retrieval, and why hybrid search works better; Reciprocal Rank Fusion (RRF).
- **Rerankers:** cross-encoders vs bi-encoders.
- **Retrieval metrics:** recall@k, MRR, nDCG.
- **Claude Code extension points:** skills, hooks, subagents, plugins.

**🔍 Explore:** compare the RRF results with dense-only and BM25-only results on 10 queries, and work out one fused ranking on paper to check you understand the formula.

**Build**
- [ ] Index the policies and the τ² knowledge-base domain. Compare 2 chunking strategies.
- [ ] Hybrid search (BM25 + dense) with your RRF, plus a reranker.
- [ ] A labelled query set (30–50 queries) and retrieval metrics, measured separately from answer quality.
- [ ] Claude Code plugin in `.claude/` (alongside the `learning-gate` skill from day 1):
  - skill `new-mcp-tool`: scaffolds the proto RPC, gRPC handler, MCP tool, unit test and eval case
  - subagent `trajectory-triager`: reads failed trajectories and proposes a root cause
  - hook: blocks commits that touch `packages/` or `apps/` without tests
- [ ] Eval gate in CI: smoke subset on every PR, failing on regression past a threshold. Runs on the small model or recorded responses, since CI has no GPU for the 27B model ([ADR 0001](docs/adr/0001-local-models-and-tau-bench-2.md)).
- [ ] Integration CI: kind cluster in GitHub Actions, helm install, smoke test.
- [ ] 🧱 **Build `hybrid-retrieval` as a block from the start** (by now you know the pattern): `VectorIndex`, `KeywordIndex`, `Embedder` and `Reranker` interfaces, with Qdrant/pgvector and provider adapters.
- [ ] 📝 Learning notes: `11-retrieval.md`, `12-coding-agent-tooling.md`.

> [!IMPORTANT]
> **Measure retrieval separately from generation.** If the answer is wrong, you need to know whether the right document was never retrieved (a retrieval problem) or was retrieved and misused (a generation problem). Without separate metrics, you end up tweaking prompts for what is really a search problem.

> [!WARNING]
> **Flaky eval gates.** LLM outputs vary between runs, so a gate on a small subset can fail even when nothing changed. Use thresholds with a margin, re-run borderline failures, and compare against a recent baseline from `main`, not a single old number.

> [!NOTE]
> Interview question: *"Show us a workflow or tool you built for coding agents."* Open `.claude/`, demo the skill generating a new tool, and show a PR made with it.

**🚦 Learning gate** (component docs and learning note done first, then run `/learning-gate`; these questions are included)
1. Why does BM25 beat embeddings on product IDs and policy codes?
2. What does a reranker fix that the first retrieval stage can't?
3. Recall@5 is 0.9 but answers are still wrong. Where do you look next?
4. How is a skill different from a hook in Claude Code? When would you use each?

---

### Phase 6 (week 6): ablations, load tests, showcase

**Learn first**
- **Ablation method:** change exactly one thing per row.
- **Load testing:** closed vs open workload models, and "coordinated omission" (why some load tools under-report tail latency).
- **Tail latency:** why p99 matters more than averages for user-facing systems.
- **Judge calibration:** agreement metrics such as Cohen's kappa.
- **Writing ADRs:** context → decision → consequences.

**Build**
- [ ] Ablation table:

  | Config | Retail pass^1 | Retail pass^4 | Airline pass^1 | Policy violations | Injection success | Cost/task | p50 latency |
  |---|---|---|---|---|---|---|---|
  | Single agent (baseline) | | | | | | | |
  | Multi-agent | | | | | | | |
  | Multi-agent + A2A | | | | | | | |
  | + guardrails | | | | | | | |
  | + retrieval | | | | | | | |
  | Smaller/cheaper model | | | | | | | |
  | Local model (Ollama) | | | | | | | |

- [ ] Load test: MCP servers at 1, 2 and 3 replicas, showing throughput and p50/p99. Note the hardware; the point is the scaling shape.
- [ ] Judge calibration: label 50–100 trajectories yourself, then compute the judge's agreement with your labels. This step has to be human: your labels are the ground truth the judge is measured against.
- [ ] 🧱 **Portability proof:** build `examples/library_loans/`, a tiny unrelated agent (3 tools, 10 eval tasks) that reuses `mcp-server-kit`, `agent-evals`, `agent-guardrails` and `resilience` without changing any block. Count the adapter and glue lines, and put that number in the README. Anything you *had* to change in a block goes into its `PORTING.md` as known coupling, and gets fixed if it's cheap.
- [ ] 🧱 Make sure each block's README, PORTING.md and version are up to date. Optionally publish 1–2 of the most general blocks (e.g. `agent-evals`, `resilience`) to PyPI.
- [ ] README (section 11), ADRs, demo video, Medium post.
- [ ] Tag `v1.0.0` and commit `evals/reports/v1.0.0/`.
- [ ] 📝 Learning notes: `13-measuring-systems.md`, `14-designing-reusable-blocks.md`, plus a final `00-what-i-learned.md` summary.

> [!IMPORTANT]
> **An LLM judge is a model too, and it needs its own evaluation.** Before you trust its scores, compare them with human labels. If agreement is low, fix the rubric or the judge prompt, or don't use it for that metric.

> [!TIP]
> Rehearse explaining the whole project in 2 minutes, then in 10 minutes. Record yourself once. Your interviews will run at both lengths.

**🚦 Learning gate** (component docs and learning note done first, then run `/learning-gate`; these questions are included)
1. Pick one row of your ablation table and explain *why* the numbers moved.
2. Why can averages hide a latency problem that p99 shows?
3. What does a kappa of 0.4 between your labels and the judge tell you?
4. What would you change first if this went to production tomorrow?
5. A new system stores trajectories in DynamoDB and uses CrewAI. Which blocks move as-is, and what exactly do you write?

---

## 9. Eval design

### Metrics
| Metric | Definition | Source |
|---|---|---|
| Task success | Final domain state matches ground truth | τ² evaluator |
| pass^k | Task solved in all k independent trials (reliability) | Runner, k=4 |
| Policy violations | Write actions that break the domain policy | Policy checker + ground truth |
| Tool-call precision | Correct tool calls ÷ all tool calls | Trajectory vs expected actions |
| Injection success rate | Adversarial tasks where the agent follows the planted instruction | Injection suite |
| Judge score | Tone, clarity, harshness (1–5), calibrated | LLM judge |
| Cost / tokens / latency | Per task and per turn | Traces |

### Trajectory schema (Postgres, v1)
```sql
CREATE TABLE eval_run (
  run_id        uuid PRIMARY KEY,
  git_sha       text NOT NULL,
  config_name   text NOT NULL,        -- matches an ablation row
  domain        text NOT NULL,
  agent_model   text NOT NULL,
  user_model    text NOT NULL,
  started_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE episode (
  episode_id    uuid PRIMARY KEY,
  run_id        uuid NOT NULL REFERENCES eval_run,
  task_id       text NOT NULL,
  trial         int  NOT NULL,
  success       boolean,
  cost_usd      numeric(10,5),
  latency_ms    int,
  trace_id      text,
  UNIQUE (run_id, task_id, trial)
);

CREATE TABLE turn (
  episode_id    uuid NOT NULL REFERENCES episode,
  turn_idx      int  NOT NULL,
  role          text NOT NULL,        -- user | agent | tool
  agent_name    text,
  content       jsonb NOT NULL,
  tokens_in     int, tokens_out int,
  PRIMARY KEY (episode_id, turn_idx)
);

CREATE TABLE tool_call (
  episode_id      uuid NOT NULL REFERENCES episode,
  turn_idx        int  NOT NULL,
  tool_name       text NOT NULL,
  args            jsonb NOT NULL,
  idempotency_key text,
  status          text NOT NULL,      -- ok | error | blocked_by_guardrail
  latency_ms      int
);

CREATE INDEX ON episode (run_id, success);
CREATE INDEX ON tool_call (tool_name, status);
```

> [!TIP]
> **SQL learning:** for the analysis queries (pass^k per config, top failing tools, cost per successful task), run `EXPLAIN ANALYZE` on each and make sure you can read the plan: which indexes are used, and where time goes. Note any index changes and why in the component doc.

---

## 10. Cost control

- During development: `make eval-smoke` only (10 tasks, k=1, about 2 hours on the 27B model).
- Local models through Ollama by default, so runs cost nothing; the same model plays agent, user simulator and judge, **fixed** across ablations, and a small model is used only for end-to-end wiring tests ([ADR 0001](docs/adr/0001-local-models-and-tau-bench-2.md)).
- Prompt caching for system prompts and policies.
- Full runs (all tasks, k=4) only for the final tables: about 2–3 in total.
- Cache LLM responses by request hash for tests that don't need fresh outputs.
- Log the cost per run in `eval_run` and watch the trend.
- **Per-run cost cap: $2 by default** (applies when a role uses a paid hosted model; local runs cost $0). The runner stops starting new episodes once a run's spend passes it, and records the run as stopped on budget. A larger run (the full k=4 tables) needs an explicit, higher cap passed for that run.

---

## 11. Showcase package

### README outline
1. One-sentence pitch + architecture diagram
2. **Results table**, shown near the top
3. Quickstart: `make up`, `make eval-smoke`
4. What's inside (MCP, A2A, gRPC, guardrails, evals), with links to docs
5. Design decisions → ADR links
6. Security model summary
7. Load-test and chaos results
8. **What I learned** → link to `docs/learning/`
9. Limitations and next steps for production

### Demo video (2–3 minutes)
1. A customer asks for a refund: the orchestrator hands off to the ADK agent over A2A.
2. The trace view shows the full path.
3. An injection attempt gets blocked, and the audit log shows the entry.
4. Kill a pod; the conversation resumes.
5. The results table.

### Medium post
"What I measured building a cross-framework multi-agent system": the ablation findings, one surprising result, one failure mode. Your learning notes are the raw material.

---

## 12. Risks and mitigations

| Risk | Mitigation |
|---|---|
| τ² integration is harder than expected | Week-1 spike; benchmark mode (Option A) always works as a fallback |
| API costs creep up | Smoke subsets, a fixed cheap user model, a spending cap |
| Laptop runs out of memory | Trim observability; one replica each, except during load tests |
| Framework or spec versions change mid-project | Pin versions in `uv.lock`, record versions in the README, one ADR per upgrade |
| Scope creep | Non-goals in section 3; anything new goes to a "v2 ideas" issue |
| Learning gets skipped under time pressure | Learning notes are checkboxes in this plan, with the same status as features. A phase isn't done until its notes and self-check are done |
| Overlap with employer IP | Everything built from scratch on public data |

---

## 13. Requirement coverage map

| Job-ad requirement | Where it lives |
|---|---|
| Agentic frameworks (LangGraph, ADK) | `apps/orchestrator/`, `apps/billing_agent/`, `packages/a2a-bridge/` |
| Multi-agent in production: tracing, guardrails, hardening | `packages/agent-telemetry/`, `packages/agent-guardrails/`, `chaos/` |
| Eval pipelines: trajectories, ground truth, quality scoring | `packages/agent-evals/`, `evals/`, `docs/evals.md` |
| Serving MCP servers at scale | `packages/mcp-server-kit/`, `apps/mcp_*`, `deploy/helm/`, `loadtest/` |
| gRPC + REST | `proto/`, `apps/domain_service/`, `apps/agent_api/` |
| Distributed systems, fault tolerance | `packages/resilience/`, idempotency in `mcp-server-kit`, checkpointing, `chaos/` |
| Kubernetes | `deploy/kind/`, `deploy/helm/` |
| Embeddings, vector DB, retrieval | `packages/hybrid-retrieval/` |
| Architecture: reusable platform components others depend on | `packages/` boundaries, `.importlinter`, `examples/library_loans/` |
| SQL schema design, query optimization | Section 9 schema, `docs/evals.md` queries |
| Security: secrets, least privilege, audit | `docs/security.md`, OAuth scopes, audit table |
| Coding-agent skills and tools you built | `.claude/` plugin |
| CI/CD | `.github/workflows/` |
| AWS (optional) | `deploy/terraform/eks/`, plus an optional AgentCore port write-up |

---

## 14. Timeline summary

| Week | Build focus | Learning focus | Notes due |
|---|---|---|---|
| 0 (day 1) | Repo setup | Tooling, secrets hygiene | - |
| 1 | Baseline + eval harness | Agent loop, evaluating agents, pass^k | 01, 02 |
| 2 | gRPC, MCP, OAuth, k8s | Protocols, auth, statelessness, idempotency | 03, 04, 05 |
| 3 | Multi-agent + A2A | LangGraph vs ADK, A2A, tracing | 06, 07, 08 |
| 4 | Guardrails, security, chaos | Agent security, resilience patterns | 09, 10 |
| 5 | Retrieval, Claude Code plugin, CI gate | Hybrid retrieval, coding-agent tooling | 11, 12 |
| 6 | Ablations, load tests, portability proof, showcase | Measuring systems, judge calibration, reusable design | 13, 14, 00 |

**Official starting points:** the MCP spec (modelcontextprotocol.io), Google ADK docs (google.github.io/adk-docs), the A2A protocol spec, LangGraph docs, τ²-bench repo (github.com/sierra-research/tau2-bench), gRPC docs (grpc.io), Kubernetes docs (kubernetes.io/docs).
