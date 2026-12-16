# opsdesk-a2a-agents

Multi-agent customer-ops platform (LangGraph + Google ADK over A2A, MCP servers on k8s,
gRPC, guardrails, trajectory evals on τ²-bench). The full plan, phase by phase, is
`opsdesk-a2a-agents-project-plan.md`: read the current phase's section before starting
work on it.

Progress lives in the plan's checkboxes and nowhere else: in the same PR that finishes a
checklist item, tick its box (`[x]`). To answer "where am I?", read the unticked boxes of
the earliest unfinished phase.

## Layout and boundaries
- `packages/*`: reusable blocks, each its own uv workspace member with its own version,
  README and tests. Ports and adapters: a block's core depends only on `typing.Protocol`
  interfaces and Pydantic models; framework, vendor and domain code (LangGraph, ADK,
  Postgres, τ²-bench, Keycloak) lives in its `adapters/`. Configuration arrives as a
  Pydantic Settings object passed in at construction.
- `apps/*`: domain wiring, mostly config and glue. A packages module never imports an app.
- `opsdesk-contracts` is the only package other blocks share.
- Rule of two: write the first version directly; extract an interface once a second
  implementation or a test fake needs it.
- New workspace member: add its top-level module to `root_packages` in `.importlinter`,
  and to the contracts that should cover it, so CI checks its imports.

## Commands
`make install` once, then `make lint` and `make test` before every commit (the Makefile
lists the rest). Python tools run through `uv run`; versions are pinned in `uv.lock`.

## Rules
- Secrets live only in `.env` (git-ignored). Every variable is listed, without a value,
  in `.env.example`. Kubernetes Secrets are created from `.env`, never from Helm values.
- Every new tool needs a unit test and an eval case.
- Package tests run without Docker or API keys: use fakes for every adapter.

## Documentation and learning (the owner uses this project to learn)
- After implementing or changing a component, update `docs/components/<name>.md`:
  what it does, how it works (flow), key concepts, design decisions + alternatives,
  pitfalls, how to observe/test it. Mark must-know concepts with `> [!IMPORTANT]`
  and pitfalls with `> [!WARNING]`.
- Every PR description ends with "What to understand here" (3-5 bullets) and
  "Concepts introduced" (linked to docs).
- Add every new term to `docs/learning/glossary.md` the first time it appears.
- One ADR per significant decision in `docs/adr/NNNN-title.md`: context → decision →
  consequences.
- Before starting a new phase, check `docs/learning/gates.md`: if the previous phase's
  gate hasn't passed, remind me to run `/learning-gate <phase>`.
- When I ask "why", explain the concept before showing code.
