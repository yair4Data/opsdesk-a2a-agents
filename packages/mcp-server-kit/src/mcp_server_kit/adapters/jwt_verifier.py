"""Verify JWT access tokens against an authorization server's published keys (JWKS).

Works with any OAuth server that issues RS256 JWTs (Keycloak locally). Nothing is asked of
the server per request: signing keys are fetched once and cached.
"""

import logging

import anyio.to_thread
import jwt
from mcp.server.auth.provider import AccessToken

logger = logging.getLogger(__name__)


class JwtVerifier:
    def __init__(self, issuer: str, jwks_url: str, audience: str) -> None:
        self._issuer = issuer
        self._audience = audience
        self._keys = jwt.PyJWKClient(jwks_url, timeout=5)

    async def verify_token(self, token: str) -> AccessToken | None:
        """None for any token that must not be accepted; the reason is logged, not returned."""
        try:
            # The key lookup may fetch over HTTP with a blocking client.
            key = await anyio.to_thread.run_sync(self._keys.get_signing_key_from_jwt, token)
            claims = jwt.decode(
                token,
                key.key,
                algorithms=["RS256"],  # fixed here: never taken from the token's own header
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["exp", "iss", "aud"]},
            )
        except jwt.PyJWTError as e:
            logger.warning("rejected token: %s", e)
            return None
        return AccessToken(
            token=token,
            client_id=str(claims.get("azp") or claims.get("client_id") or ""),
            scopes=str(claims.get("scope", "")).split(),
            expires_at=int(claims["exp"]),
            subject=claims.get("sub"),
        )
