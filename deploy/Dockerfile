# One image per app: docker build --build-arg APP=mcp-orders --target app -f deploy/Dockerfile .
FROM ghcr.io/astral-sh/uv:0.13.15 AS uv

FROM python:3.13-slim-bookworm AS build
COPY --from=uv /uv /usr/local/bin/uv
# tau2 is installed from git
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ARG APP
COPY pyproject.toml uv.lock ./
COPY packages packages
COPY apps apps
RUN UV_PYTHON_DOWNLOADS=0 uv sync --frozen --no-dev --no-editable --package "$APP"

FROM python:3.13-slim-bookworm AS app
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
USER 1000

# The domain service also needs tau2's retail data, passed as a second build context:
#   --target domain --build-context tau2retail=$TAU2_DATA_DIR/tau2/domains/retail
FROM app AS domain
COPY --from=tau2retail . /data/tau2/domains/retail
ENV TAU2_DATA_DIR=/data
