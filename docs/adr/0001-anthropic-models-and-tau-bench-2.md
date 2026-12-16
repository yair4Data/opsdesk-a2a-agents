# 0001. Claude Sonnet 5.5 for every benchmark role; τ-bench pinned to v2.0.0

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
| Agent | `claude-sonnet-5-5` (`anthropic/claude-sonnet-5-5`) | Every benchmark and eval run, development and published |
| User simulator | `claude-sonnet-5-5` | Every benchmark and eval run, never changed |
| `COMMUNICATE` judge | `claude-sonnet-5-5` | Every benchmark and eval run, never changed |
| Any role | `claude-haiku-5-5` (`anthropic/claude-haiku-5-5`) | End-to-end wiring tests only: they check the plumbing works, and their scores are never reported |

The user simulator and the judge are fixed because changing either one moves every score
(plan, phase 1 warning). Sonnet rather than Haiku is used for the simulator, because a weak
simulator produces unrealistic customers that distort the measurement. Sonnet rather than
Opus, because these two roles run on every turn of every trial and Sonnet costs half as much.
One model for every scored role keeps runs comparable and the cost predictable; the
"smaller/cheaper model" ablation row (phase 6) is the place to measure Haiku as the agent.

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
- **Opus as the benchmark agent:** higher scores likely, at double the cost of every run. Not
  needed to demonstrate the system; can be added later as an ablation row.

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
- **Haiku numbers never enter a results table.** End-to-end tests that use Haiku assert only
  that an episode completes and is stored, not its score.
- **Credentials:** our own code builds the client with no arguments, so the SDK picks up either
  an `ant auth login` profile (the owner) or `ANTHROPIC_API_KEY` (anyone else). τ² calls models
  through LiteLLM, which reads `ANTHROPIC_API_KEY`; whether it can use a profile instead is a
  phase 1 spike question.
