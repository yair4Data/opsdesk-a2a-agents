# Kubernetes basics

## In one sentence

You declare the state you want (this image, this many copies, reachable under this name), and
controllers keep replacing disposable pods until reality matches.

## How it works

| Object | Here |
|---|---|
| **Deployment** | domain service, both MCP servers, Keycloak |
| **StatefulSet** + volume | Postgres: its data must outlive the pod |
| **Service** | a stable name for each, load-balancing over the *ready* pods |
| **Secret** / **ConfigMap** | passwords from `.env` / the Keycloak realm |
| **HPA** | 1 to 3 replicas of each MCP server, by CPU |

**Three probes, three questions.**

| Probe | Question | If it fails |
|---|---|---|
| Startup | Has it booted? | The others wait |
| Readiness | Can it take traffic now? | Out of the Service, no restart |
| Liveness | Is it stuck? | Restart |

**The autoscaler.** `desired = ceil(current × metric / target)`. For CPU the metric is usage as a
percentage of the pod's *request*: 100m requested, 140m used, target 70% gives 2 replicas for 1.

**`make up`:** create the kind cluster, build images and load them into it, make the Secret from
`.env`, install the Helm chart, wait for the rollouts.

## What surprised me / what I got wrong at first

- **Service links.** Kubernetes injects `<SERVICE>_PORT=tcp://...` for every Service. That
  overwrote `DOMAIN_SERVICE_PORT` and crash-looped the domain service. Every pod now sets
  `enableServiceLinks: false`.
- **The cluster can't see local images.** They have to be loaded into kind.
- **The same tag means no rollout.** Rebuilding `:dev` changes nothing Kubernetes can see, so
  `make up` restarts the Deployments itself.
- **A changed Postgres password doesn't apply.** The volume keeps the one it was created with.
- **No `replicas` on an autoscaled Deployment,** or every `helm upgrade` resets the count.

## Trade-offs and alternatives

- **CPU as the scaling signal.** Built in, but an MCP server mostly waits on gRPC and Postgres, so
  CPU can stay low while requests queue. Requests in flight or latency would be better and need
  custom metrics. Phase 6 measures this.
- **One chart vs a chart per service.** Nothing here installs alone, so one chart.
- **NodePorts vs Ingress.** Four fixed local ports don't justify a controller.
- **Secrets outside Helm.** Helm stores values in its release history; a Secret made from `.env`
  stays out of it.

## How it shows up in this repo

- [`deploy/helm/opsdesk`](../../deploy/helm/opsdesk), [`deploy/up.sh`](../../deploy/up.sh),
  [`deploy/kind.yaml`](../../deploy/kind.yaml).
- [platform](../components/platform.md), [ADR 0010](../adr/0010-local-kubernetes.md),
  [primer §4](primers/02-phase-2.md).

## Interview questions I can now answer

- **What does the HPA scale on, and what are the risks for an I/O-bound service?** Here, CPU as a
  percentage of the request. An I/O-bound service can be saturated at low CPU, so it scales late
  or never. Too many replicas can also overload what they share, such as Postgres.
- **Why must liveness not check the database?** A database outage would restart every pod in a
  loop: nothing gets fixed, and the database gets a burst of reconnects when it returns.
- **Why does the domain service have one replica?** It holds episodes in memory. A second one
  would get calls for episodes it never saw.
- **Request vs limit?** The request is reserved by the scheduler. The limit is a ceiling: above it
  CPU is throttled, and memory gets the container killed.
- **What happens when a pod dies mid-request?** The caller gets a connection error, the Service
  stops routing to that pod and the Deployment starts another. A retry reaches a healthy replica,
  and the idempotency key makes it safe for writes.
