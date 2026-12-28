# Platform: the local Kubernetes deployment

`make up` runs the domain service, both MCP servers, Postgres and Keycloak in a
[kind](https://kind.sigs.k8s.io/) cluster. Needs Docker, `kind`, `kubectl`, `helm`, a filled
`.env` and tau2's data (`TAU2_DATA_DIR`).

| Part | Role |
|---|---|
| [`deploy/up.sh`](../../deploy/up.sh) | What `make up` does. |
| [`deploy/Dockerfile`](../../deploy/Dockerfile) | One image per app; the domain image also carries tau2's retail data. |
| [`deploy/kind.yaml`](../../deploy/kind.yaml) | The cluster and its localhost ports. |
| [`deploy/helm/opsdesk`](../../deploy/helm/opsdesk) | One chart for the whole platform. |
| [`deploy/smoke.py`](../../deploy/smoke.py) | `make smoke`: token, episode, one tool call. |

Design record: [ADR 0010](../adr/0010-local-kubernetes.md).

## How it works

```mermaid
flowchart LR
    E[.env] -->|Secret| P
    R[deploy/keycloak] -->|ConfigMap| K
    H[host: agents, eval runner] -->|:8001 :8002| M
    H -->|:8080| K
    H -->|:50051| D
    subgraph P[kind cluster]
        M[mcp-orders, mcp-billing<br/>1-3 replicas] -->|gRPC| D[domain-service<br/>1 replica]
        M --> G[(postgres)]
        M -->|JWKS| K[keycloak]
    end
```

`make up` creates the cluster if missing, builds and loads the images, installs
metrics-server, creates the Secret and ConfigMap, installs the chart and restarts the apps.
It is safe to re-run.

"Seed data" needs no step of its own: retail data is inside the domain image, the MCP servers
create their table at start, and Keycloak imports the realm.

## Key concepts

> [!IMPORTANT]
> **Stateless scales, stateful doesn't.** The MCP servers have autoscalers. The domain
> service keeps episodes in memory, so it has exactly one replica and restarting it loses
> every running episode.

> [!IMPORTANT]
> **Three probes, three questions.** Startup: has it booted? Readiness: should it get
> traffic (dependencies included)? Liveness: is it stuck and worth restarting (never checks
> dependencies)?

> [!IMPORTANT]
> **Requests and limits.** A request is what the scheduler reserves; the autoscaler's CPU
> percentage is measured against it.

- **Secrets:** only the listed variables of `.env` enter the Secret, and each container gets
  only the keys it needs.
- **One issuer, two addresses:** Keycloak always issues tokens as
  `http://localhost:8080/...`, while pods fetch its keys through the `keycloak` Service.

## Pitfalls

> [!WARNING]
> **Service links.** By default Kubernetes injects `<SERVICE>_PORT=tcp://...` for every
> Service, which overwrote `DOMAIN_SERVICE_PORT` and crash-looped the domain service. Every
> pod sets `enableServiceLinks: false`.

> [!WARNING]
> **Changing `POSTGRES_PASSWORD` after the first `make up` breaks it:** Postgres keeps the
> password its volume was created with. `make down`, then `make up` (the data is lost).

> [!WARNING]
> **Ports 8001, 8002, 8080 and 50051 must be free.** Stop the Compose Keycloak and any
> locally run servers first.

> [!WARNING]
> **Values in `.env` are taken literally** when the Secret is made: don't quote them. The
> Postgres password goes into a URL, so keep it to letters and digits.

> [!WARNING]
> **A dev setup.** Plain HTTP, Keycloak in dev mode, gRPC without authentication. Ports are
> bound to localhost only.

## How to observe and test it

```sh
make up
make smoke
make eval MODE=platform TASKS=0   # a real episode through the cluster (needs make db-up, Ollama)
kubectl --context kind-opsdesk get pods,hpa
kubectl --context kind-opsdesk logs deploy/mcp-orders
make down   # deletes the cluster and its data
```
