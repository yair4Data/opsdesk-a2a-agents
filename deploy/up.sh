#!/usr/bin/env bash
# `make up`: kind cluster -> build images -> load them -> Secret from .env -> helm install.
# Safe to re-run: it rebuilds and restarts the apps.
set -euo pipefail
cd "$(dirname "$0")/.."

CLUSTER=opsdesk
ENV_FILE=${ENV_FILE:-.env}
SECRETS="POSTGRES_PASSWORD KEYCLOAK_ADMIN_PASSWORD AGENT_ORCHESTRATOR_CLIENT_SECRET
AGENT_ACCOUNT_CLIENT_SECRET AGENT_ORDER_CLIENT_SECRET AGENT_BILLING_CLIENT_SECRET"
# Every command names the cluster, so another current context is never touched.
kube() { kubectl --context "kind-$CLUSTER" "$@"; }

for tool in docker kind kubectl helm; do
  command -v "$tool" >/dev/null || { echo "$tool is not installed" >&2; exit 1; }
done
[ -f "$ENV_FILE" ] || { echo "$ENV_FILE not found: copy .env.example" >&2; exit 1; }
for name in $SECRETS; do
  grep -q "^$name=." "$ENV_FILE" || { echo "set $name in $ENV_FILE" >&2; exit 1; }
done
TAU2_DATA_DIR=${TAU2_DATA_DIR:-$(sed -n 's/^TAU2_DATA_DIR=//p' "$ENV_FILE")}
retail="$TAU2_DATA_DIR/tau2/domains/retail"
[ -f "$retail/db.json" ] || { echo "set TAU2_DATA_DIR: no db.json in $retail" >&2; exit 1; }

kind get clusters | grep -qx "$CLUSTER" || kind create cluster --name "$CLUSTER" --config deploy/kind.yaml

build() { # app, target, extra args
  local app=$1 target=$2
  shift 2
  docker build -q -f deploy/Dockerfile --build-arg "APP=$app" --target "$target" \
    -t "opsdesk/$app:dev" "$@" .
  kind load docker-image "opsdesk/$app:dev" --name "$CLUSTER"
}
build domain-service domain --build-context "tau2retail=$retail"
build mcp-orders app
build mcp-billing app

# The autoscalers need pod CPU numbers. kind's kubelet certificates are self-signed.
helm upgrade --install metrics-server metrics-server --kube-context "kind-$CLUSTER" \
  --repo https://kubernetes-sigs.github.io/metrics-server/ --version 3.14.0 \
  -n kube-system --set 'args={--kubelet-insecure-tls}'

# Only the listed variables go in. Values are taken literally: no quotes in the env file.
grep -E "^($(echo $SECRETS | tr ' ' '|'))=" "$ENV_FILE" |
  kube create secret generic opsdesk --from-env-file=/dev/stdin --dry-run=client -o yaml |
  kube apply --server-side --force-conflicts -f -
kube create configmap opsdesk-realm --from-file=deploy/keycloak --dry-run=client -o yaml |
  kube apply -f -

helm upgrade --install opsdesk deploy/helm/opsdesk --kube-context "kind-$CLUSTER"
# The image tag doesn't change, so restart to pick up a rebuild (and new secrets).
kube rollout restart deployment domain-service mcp-orders mcp-billing keycloak
for d in keycloak domain-service mcp-orders mcp-billing; do
  kube rollout status deployment "$d" --timeout=6m
done
kube rollout status statefulset postgres --timeout=3m
