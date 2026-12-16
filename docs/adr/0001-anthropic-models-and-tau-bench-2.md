# 0001. Anthropic models for every role; τ-bench pinned to v2.0.0

- **Status:** accepted
- **Date:** 2026-12-16

## Context

Phase 1 needs a model for each LLM role in an eval run, and a τ²-bench version to build
against. Out of the box, τ²-bench runs on OpenAI models: its user simulator and its
`COMMUNICATE` judge both default to an OpenAI model. τ-bench 2.0 scores aren't comparable to
1.x scores.

The owner wants Anthropic models as the default everywhere, with no OpenAI dependency.

## Decision

**Models** (LiteLLM names, which τ²-bench uses, in brackets):

| Role | Model | When |
|---|---|---|
| Agent | `claude-sonnet-5-5` (`anthropic/claude-sonnet-5-5`) | Development: smoke runs, debugging, ablation drafts |
| Agent | `claude-opus-5-5` (`anthropic/claude-opus-5-5`) | Benchmark runs that produce published tables |
| User simulator | `claude-sonnet-5-5` | Every run, never changed |
| `COMMUNICATE` judge | `claude-sonnet-5-5` | Every run, never changed |

The user simulator and the judge are fixed because changing either one moves every score
(plan, phase 1 warning). Sonnet rather than Haiku is used for the simulator, because a weak
simulator produces unrealistic customers that distort the measurement. Sonnet rather than
Opus, because these two roles run on every turn of every trial and Sonnet costs half as much.

**Benchmark:** τ-bench **v2.0.0** (git tag `v2.0.0`, released 2026-10-20), pinned in
`uv.lock` when it's added in phase 1. Any upgrade gets its own ADR.

## Alternatives rejected

- **τ²'s OpenAI defaults:** comparable to the public leaderboard, but needs a second provider
  and contradicts the Anthropic-only requirement.
- **τ-bench v1.0.1:** its only advantage is comparability with older published numbers. Once
  the user simulator is a Claude model instead of the leaderboard's, our numbers aren't
  comparable to *any* public table, so that advantage is gone. v2.0.0 is maintained, supports
  Python 3.13, and includes `banking_knowledge`, which phase 5 retrieval can use.
- **Opus as the simulator:** better customers, at double the cost on the most frequent calls.

## Consequences

- **Our numbers aren't comparable to the public leaderboard.** Every comparison is against our
  own baseline under the same fixed simulator and judge. The README and results tables say this
  explicitly.
- **No sampling control.** Current Claude models reject `temperature` (and `top_p`/`top_k`),
  while τ²'s custom-run user simulator defaults to temperature 0. The phase 1 spike must confirm
  τ² runs with no `temperature` in the user-simulator or judge arguments. Without temperature 0,
  repeated trials differ more, so pass^k and multiple trials matter even more.
- **Effort is a recorded setting.** Claude Opus 5.5 defaults to effort `medium` and Sonnet 5.5
  to `high`. Every `eval_run` records the effort used for each role, and a run's effort is
  never left to defaults.
- **Credentials:** τ² calls models through LiteLLM, which reads `ANTHROPIC_API_KEY`, so eval
  runs need an API key in `.env`, not only an `ant auth login` session.
- **Dev vs final agent:** development numbers (Sonnet) are not the published numbers (Opus). The
  ablation table is produced only with the Opus runs.
