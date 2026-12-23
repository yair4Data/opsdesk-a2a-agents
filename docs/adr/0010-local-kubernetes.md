# 0010. Local Kubernetes: kind and one Helm chart

- **Status:** accepted
- **Date:** 2026-12-23

## Context

The platform has to come up on a fresh laptop with one command and behave like a real
deployment: probes, limits, autoscaling, secrets.

## Decision

- **kind, one node,** with NodePorts published on localhost, so the agents and eval runner
  (on the host, next to Ollama) reach it without port-forwards.
- **One chart, `opsdesk`,** with every component as templates; the two MCP servers come from
  one loop over values.
- **One Dockerfile** with an `APP` build argument; `.dockerignore` denies everything but the
  workspace.
- **The Secret is made from `.env` by `up.sh`, not by Helm,** so no secret lands in values or
  release history. The realm ConfigMap is made from the same file Compose uses.
- **HPA on CPU for the MCP servers only,** with metrics-server.

## Alternatives rejected

- **A subchart per service.** More files and value plumbing, and nothing installs alone.
- **Bitnami Postgres and Keycloak charts.** Large dependencies for two dev-mode containers.
- **Ingress.** Needs a controller for what four NodePorts do.

## Consequences

- The domain service is a single point of failure and can't be scaled.
- MCP servers are I/O-bound, so CPU is a weak scaling signal; request rate or latency would
  be better and needs custom metrics.
- Pods can reach each other freely: no NetworkPolicy, and gRPC has no authentication.
- `make up` restarts the apps every time, which ends running episodes.
