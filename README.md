# opsdesk-a2a-agents

Multi-agent customer-ops platform: LangGraph + Google ADK over A2A, stateless
OAuth-protected MCP servers on Kubernetes, gRPC services, guardrails, and a trajectory
eval pipeline on τ²-bench.

**Status:** phase 0, repository setup. See the
[project plan](opsdesk-a2a-agents-project-plan.md) for the architecture and roadmap.

## Quickstart

Requires [uv](https://docs.astral.sh/uv/) and Python 3.13.

```bash
make install   # workspace + dev tools + git hooks
make lint      # ruff, mypy --strict, import-linter
make test      # pytest with coverage
```

## Layout

| Folder | Contents |
|---|---|
| `packages/` | Reusable blocks, each an independent package |
| `apps/` | Domain wiring for this system |
| `docs/` | ADRs, component docs, learning notes |

## What I learned

Learning notes, glossary and learning-gate log live in [`docs/learning/`](docs/learning/).
