# 0001. Local models via Ollama by default; τ-bench pinned to v2.0.0

- **Status:** accepted; confirmed by the phase 1 spike (see Spike results)
- **Date:** 2026-12-16

## Context

Phase 1 needs a model for each LLM role in an eval run (agent, user simulator, judge), and a
τ²-bench version to build against.

The owner's constraint: **the project must cost nothing to run.** No paid API usage, for
development or for benchmark runs. The owner's machine is an Apple M3 Pro with 36 GB of
unified memory, with Ollama installed.

Out of the box, τ²-bench uses OpenAI models for its user simulator and its `COMMUNICATE`
judge. It calls every model through LiteLLM, which also supports local Ollama models
(`ollama_chat/<model>`). τ-bench 2.0 scores aren't comparable to 1.x scores.

## Decision

**Every LLM role runs on a local model served by Ollama by default.** The model is
configuration (a LiteLLM model string), so anyone with an API key can point any role at a
hosted model (e.g. `anthropic/claude-sonnet-5-5`) without code changes. Hosted models are an
option for other users, never a requirement.

| Role | Default | When |
|---|---|---|
| Agent, user simulator, `COMMUNICATE` judge | `qwen3.8:27b-q4_K_M` (`ollama_chat/qwen3.8:27b-q4_K_M`) | Every scored run; never changed between runs that are compared |
| Any role | A small local model (e.g. `qwen3:4b`, 2.5 GB) | End-to-end wiring tests and CI only: they check the plumbing works, and their scores are never reported |

**Main model: Qwen3.8 27B**, the owner's choice: Alibaba's newest Qwen that fits this machine
(18 GB at 4-bit, December 2026), with tool calling and an optional thinking mode. It's a dense
model: every parameter is used for every token, so it's slower than a mixture-of-experts model
of similar size.

The tag is pinned (`27b-q4_K_M`, not `latest`), because Ollama updates `latest` in place, and
every `eval_run` also records the model's digest (`ollama show`), so a silently changed model
can't be mistaken for a change in our system.

The phase 1 spike confirms on a few τ² retail tasks that tool calls are well-formed, measures
seconds per episode, and compares the `27b-mlx` build's speed on Apple Silicon. If speed or
memory turns out unworkable, the fallback is `gpt-oss:20b` (14 GB, mixture-of-experts).

Using one model for all three roles means Ollama keeps a single copy in memory.

**Benchmark:** τ-bench **v2.0.0** (git tag `v2.0.0`, released 2026-10-20), pinned in
`uv.lock` when it's added in phase 1. Any upgrade gets its own ADR.

## Alternatives rejected

- **Hosted models by default (Anthropic, OpenAI):** better scores, but every run costs money,
  which the owner ruled out. Kept as an optional configuration.
- **Other Qwen versions (`qwen3.6`, `qwen3:30b`):** older than Qwen3.8 and no smaller in
  practice; `qwen3:30b` is faster (mixture-of-experts) and remains an option if speed matters.
- **`qwen4` (35B):** the newest Qwen, but its smallest download is 37 GB, more than the
  machine's 36 GB of memory.
- **DeepSeek:** the full models are hundreds of GB, and DeepSeek V3.2 has been retired from
  Ollama. The small distilled versions are reasoning-focused and reported to be weak at the
  strict output format tool calls need.
- **τ-bench v1.0.1:** its only advantage is comparability with older published numbers. With
  local models in every role, our numbers aren't comparable to any public table anyway, so
  that advantage is gone. v2.0.0 is maintained, supports Python 3.13, and includes
  `banking_knowledge`, which phase 5 retrieval can use.

## Consequences

- **Scores will be much lower than the public leaderboard's, and aren't comparable to it.**
  The project's claims are about *relative* changes measured under fixed conditions (does
  multi-agent, guardrails or retrieval move the numbers?), which a local model supports as
  well as a hosted one. The README says this explicitly. Small models may even benefit more
  from narrow context and retrieval, which makes the ablations more interesting.
- **Zero cost, but slow.** A dense 27B model on a laptop GPU is slow: episodes take
  minutes, and a single Mac serves only a few requests at once, so concurrency is low. Smoke runs stay small (10 tasks, k=1); full
  k=4 runs run overnight. Every `eval_run` records wall-clock time and tokens instead of only
  dollars.
- **Memory is the binding constraint.** The model runs on the host, using the Metal GPU, not
  inside kind. The model plus the Kubernetes stack (Postgres, Keycloak, Qdrant, observability)
  must fit in 36 GB together. If they don't, use the smaller model, or trim observability as
  the plan's risk table already allows.
- **Sampling is controllable again.** Local models accept `temperature`, so the user simulator
  and judge run at temperature 0 as τ² intends, and runs vary less.
- **Thinking costs time.** Models with a thinking mode can produce long reasoning on every
  turn. The spike kept it on for scored runs (below); the setting is recorded per run.
- **The cost cap still exists for hosted models.** The runner's per-run cost cap ($2 default,
  plan section 10) applies when a role points at a paid provider. Local runs cost $0.
- **CI can't run the main model.** GitHub's runners have no GPU. The CI eval gate uses the
  small model or recorded responses (the plan's "cache LLM responses by request hash"), and
  the real scored runs happen on the owner's machine.

## Spike results (2026-12-16)

Retail task 0 (a two-item exchange), seed 300, temperature 0, the same model in every role,
τ² v2.0.0. One run per row, so these are indications, not measurements of reliability.

| Build | Thinking | Result | Wall time | Agent tool calls |
|---|---|---|---|---|
| `qwen3.8:27b-q4_K_M` (pinned, GGUF, digest `25b843619e94`) | on | **reward 1.0** | 12.5 min | the 5 reference calls exactly |
| `qwen3.8:27b-q4_K_M` | off | crashed at step 25: an empty reply where the write call belonged | 5 min to crash | 4 lookups, no write |
| `qwen3.8:latest` (MLX runner, nvfp4, digest `1aa3ff0f831c`) | off | reward 1.0 | 21.5 min | 7 (two extra lookups) |

- **Keep the pinned GGUF build, with thinking on.** It was the only configuration to solve
  the task with no wasted calls, and per call it ran several times faster than the MLX
  build on this machine (agent turns ~4–30 s against ~70–110 s, thinking off on both).
- **Thinking off is cheaper per turn but broke the write step.** The empty reply came at
  the moment the agent had to call `exchange_delivered_order_items`; an earlier run of the
  MLX build hung at the same step. Our agent wrapper retries empty replies (ADR 0002).
- **Tool calls are well-formed** through LiteLLM's `ollama_chat/` provider: valid JSON
  arguments matching the schemas. `reasoning_effort` has no effect on Ollama; thinking is
  switched with `think: false`.
- **Memory:** loaded with a 32K context, the pinned build takes 17.6 GB, all on the GPU
  (the MLX build: 20 GB), leaving about 18 GB for macOS and the Kubernetes stack.
- **An episode takes about 12 minutes**, so 10 tasks at k=1 take about 2 hours run one at
  a time. The owner chose to run `make eval-smoke` on the 27B model anyway, accepting
  about 2 hours per smoke run; CI's eval gate uses the small model or recorded responses.
