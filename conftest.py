import os

# Importing tau2 loads .env into the environment. Claim this variable first, so the Postgres
# tests run only when the shell asks for them (`make test-db`): tests need no Docker.
os.environ.setdefault("OPSDESK_TEST_DATABASE_URL", "")
