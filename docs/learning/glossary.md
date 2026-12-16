# Glossary

One line per term, added the first time it appears, with a link to where it's used.

- **agent loop**: call the model, run any tool calls it asks for, send the results back, repeat until it gives a final answer or a limit stops it. [primer](primers/01-phase-1.md)
- **Dependabot**: GitHub's bot that opens PRs to update dependencies (version updates, from `.github/dependabot.yml`) and to fix known vulnerabilities (security updates, a repo setting). [.github/dependabot.yml](../../.github/dependabot.yml)
- **dual-control**: a τ²-bench setting where the simulated user also has tools (e.g. on their phone), so the agent must guide the user rather than act alone. [primer](primers/01-phase-1.md)
- **gitleaks**: a scanner that looks for secrets (API keys, tokens) in files and git history. Runs as a pre-commit hook. [.pre-commit-config.yaml](../../.pre-commit-config.yaml)
- **import contract**: an import-linter rule about which modules may import which, checked in CI so block boundaries can't erode. [.importlinter](../../.importlinter)
- **lockfile**: a file (`uv.lock`) pinning the exact version of every direct and transitive dependency, so every machine installs the same set. [uv.lock](../../uv.lock)
- **pass@k**: the chance that at least one of k tries at a task succeeds; rises with k. [primer](primers/01-phase-1.md)
- **pass^k**: the chance that all k tries at a task succeed; falls with k and measures reliability. [primer](primers/01-phase-1.md)
- **pre-commit hook**: a check git runs before creating a commit; if it fails, the commit is refused. [.pre-commit-config.yaml](../../.pre-commit-config.yaml)
- **prompt caching**: the provider stores a repeated request prefix (tools, system prompt, history) and bills re-reads of it at a fraction of the price; any byte change in the prefix invalidates it. [primer](primers/01-phase-1.md)
- **reward basis**: the list of checks (DB, COMMUNICATE, ...) a τ²-bench task is scored on; the reward is their product, so all must pass. [primer](primers/01-phase-1.md)
- **standard error**: how much a measured rate would vary between repeated samples, sqrt(p(1-p)/n); about ±2 SE gives a 95% interval. [primer](primers/01-phase-1.md)
- **tool call**: a structured request from the model (tool name + JSON arguments) that your code executes and answers with a tool result. [primer](primers/01-phase-1.md)
- **user simulator**: in τ²-bench, an LLM playing the customer from a hidden scenario, so conversations can be run and scored automatically. [primer](primers/01-phase-1.md)
- **uv workspace**: several Python packages in one repo sharing a single lockfile and virtual environment, each keeping its own `pyproject.toml` and version. [pyproject.toml](../../pyproject.toml)
- **virtual workspace root**: a workspace root that is not a package itself, only a container for its members. [pyproject.toml](../../pyproject.toml)
