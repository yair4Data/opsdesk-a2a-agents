.PHONY: install lint test proto test-db db-up db-down auth-up smoke eval up down eval-smoke eval-full load-test chaos

install: ## Install every workspace member + dev tools, and the git hooks
	uv sync --all-packages
	uv run pre-commit install

lint: ## Lint, format check, strict types, block boundaries
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy
	uv run lint-imports

proto: ## Lint proto/ and regenerate packages/opsdesk-proto (commit the result)
	buf lint
	buf generate

test: ## Unit tests with coverage (no Docker, no API keys)
	uv run pytest --cov=packages --cov=apps --cov-report=term-missing

test-db: ## Postgres adapter tests in their own database, opsdesk_test (make db-up first)
	docker compose exec -T postgres sh -c 'createdb -U opsdesk opsdesk_test 2>/dev/null || true'
	set -a; . ./.env; set +a; uv run pytest packages/agent-evals/tests/test_postgres_store.py \
		packages/mcp-server-kit/tests/test_postgres_idempotency.py -v

db-up: ## Local Postgres in Docker (compose.yaml), waits until it accepts connections
	docker compose up -d --wait postgres

auth-up: ## Local Keycloak with the opsdesk realm (needs the Keycloak variables in .env)
	@set -a; . ./.env; set +a; for v in KEYCLOAK_ADMIN_PASSWORD AGENT_ORCHESTRATOR_CLIENT_SECRET \
		AGENT_ACCOUNT_CLIENT_SECRET AGENT_ORDER_CLIENT_SECRET AGENT_BILLING_CLIENT_SECRET; do \
		eval "[ -n \"\$$$$v\" ]" || { echo "set $$v in .env"; exit 1; }; done
	docker compose up -d keycloak

db-down: ## Stop local Postgres (data is kept in the pgdata volume)
	docker compose down

TASKS ?= 0
TRIALS ?= 1
MODE ?= benchmark
AGENT ?= baseline
eval: ## Run the baseline on tau2 retail: make eval TASKS=0,1,2 TRIALS=1 (needs db-up + Ollama; MODE=platform also make up; AGENT=team)
	uv run opsdesk-eval --tasks $(TASKS) --trials $(TRIALS) --mode $(MODE) --agent $(AGENT)

SMOKE_TASKS := 0,1,2,3,4,5,6,7,8,9
eval-smoke: ## 10 fixed retail tasks, k=1, main local model (~2 h; needs db-up + Ollama)
	uv run opsdesk-eval --tasks $(SMOKE_TASKS) --trials 1 --config-name smoke --mode $(MODE) --agent $(AGENT)

# Targets below are filled in by later phases.
up: ## kind cluster -> build images -> helm install -> seed data (ENV_FILE=.env)
	deploy/up.sh

smoke: ## One authenticated tool call through the running cluster (after make up)
	@f="$${ENV_FILE:-.env}"; case "$$f" in /*) ;; *) f="./$$f";; esac; \
	set -a; . "$$f"; set +a; uv run python deploy/smoke.py

down: ## Delete the kind cluster, its Postgres data included
	kind delete cluster --name opsdesk

eval-full: ## All tasks, k=4: final tables only
	@echo "make eval-full: not implemented yet (phase 6)"; exit 1

load-test:
	@echo "make load-test: not implemented yet (phase 6)"; exit 1

chaos:
	@echo "make chaos: not implemented yet (phase 4)"; exit 1
