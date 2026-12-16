.PHONY: install lint test up down eval-smoke eval-full load-test chaos

install: ## Install every workspace member + dev tools, and the git hooks
	uv sync --all-packages
	uv run pre-commit install

lint: ## Lint, format check, strict types, block boundaries
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy
	uv run lint-imports

test: ## Unit tests with coverage (no Docker, no API keys)
	uv run pytest --cov=packages --cov=apps --cov-report=term-missing

# Targets below are filled in by later phases.
up: ## kind cluster -> build images -> helm install -> seed data
	@echo "make up: not implemented yet (phase 2)"; exit 1

down:
	@echo "make down: not implemented yet (phase 2)"; exit 1

eval-smoke: ## 10 fixed retail tasks, k=1, main local model (~2 h)
	@echo "make eval-smoke: not implemented yet (phase 1)"; exit 1

eval-full: ## All tasks, k=4: final tables only
	@echo "make eval-full: not implemented yet (phase 6)"; exit 1

load-test:
	@echo "make load-test: not implemented yet (phase 6)"; exit 1

chaos:
	@echo "make chaos: not implemented yet (phase 4)"; exit 1
