# Glossary

One line per term, added the first time it appears, with a link to where it's used.

- **Dependabot**: GitHub's bot that opens PRs to update dependencies (version updates, from `.github/dependabot.yml`) and to fix known vulnerabilities (security updates, a repo setting). [.github/dependabot.yml](../../.github/dependabot.yml)
- **gitleaks**: a scanner that looks for secrets (API keys, tokens) in files and git history. Runs as a pre-commit hook. [.pre-commit-config.yaml](../../.pre-commit-config.yaml)
- **import contract**: an import-linter rule about which modules may import which, checked in CI so block boundaries can't erode. [.importlinter](../../.importlinter)
- **lockfile**: a file (`uv.lock`) pinning the exact version of every direct and transitive dependency, so every machine installs the same set. [uv.lock](../../uv.lock)
- **pre-commit hook**: a check git runs before creating a commit; if it fails, the commit is refused. [.pre-commit-config.yaml](../../.pre-commit-config.yaml)
- **uv workspace**: several Python packages in one repo sharing a single lockfile and virtual environment, each keeping its own `pyproject.toml` and version. [pyproject.toml](../../pyproject.toml)
- **virtual workspace root**: a workspace root that is not a package itself, only a container for its members. [pyproject.toml](../../pyproject.toml)
