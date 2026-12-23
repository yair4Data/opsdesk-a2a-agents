# 0009. MCP authorization: JWTs checked locally, one scope per tool

- **Status:** accepted
- **Date:** 2026-12-23

## Context

The MCP servers move money and accepted any caller. Each agent should be able to do only its
own job, whatever its prompt is talked into.

## Decision

- **Servers are OAuth resource servers.** The MCP SDK provides the bearer middleware, the 401
  challenge and Protected Resource Metadata; the kit adds the token check and the scopes.
- **`JwtVerifier` checks tokens locally** against the issuer's JWKS: RS256 only, issuer,
  audience (the server's own URL) and expiry. It implements the SDK's `TokenVerifier`
  protocol, so it is the interface; the kit defines no second one.
- **One required scope per tool,** in `tools.json`: `accounts:read|write`,
  `orders:read|write`, `billing:refund`. Checked before an idempotency key is claimed.
- **One OAuth client per agent** (client credentials). Keycloak's client scopes add the
  audience, so a client's tokens are valid only at servers it has a scope for.
- **Keycloak runs from `compose.yaml` for now,** importing `deploy/keycloak/`. The Helm chart
  will reuse the same realm file in the cluster. Secrets come from `.env`.
- **`build_app` requires a `verifier` argument.** `None` turns authentication off, only on
  purpose; the server entry points always pass one.

## Alternatives rejected

- **Token introspection** (ask Keycloak about each token). Sees revocation at once, but adds
  a call per request and makes Keycloak a single point of failure.
- **Scopes per server only.** The account agent needs to read orders but not change them.
- **HTTP 403 for a missing tool scope.** The tool name is inside the JSON-RPC body, past the
  HTTP middleware.

## Consequences

- A revoked client keeps working until its token expires (Keycloak default: 5 minutes).
- A missing scope is a JSON-RPC error, so a client gets no OAuth step-up challenge.
- The token does not limit which episode or customer it acts on; `episode_id` is still taken
  from `_meta`.
- Agents don't fetch tokens yet: the eval runner's switch to platform mode will.
