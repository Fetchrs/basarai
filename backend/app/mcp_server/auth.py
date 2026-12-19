"""Agent sign-in: Clerk OAuth access tokens mapped to the web app's User.

Only OAuth access tokens issued for this MCP server are accepted. They are told
apart from web session tokens by their `typ` header and their audience. Their
`azp` is the Agent's client id, so the web rule on authorized parties does not
apply here, and that rule is left untouched.
"""

import logging

import anyio
import jwt
from jwt import PyJWKClientConnectionError, PyJWKClientError, PyJWTError
from mcp.server.auth.provider import AccessToken

from app.config import settings
from app.core.auth import User, _jwks_client, resolve_profile

logger = logging.getLogger(__name__)

# RFC 9068 access token types; Clerk session tokens are typ "JWT".
_ACCESS_TOKEN_TYPES = {"at+jwt", "application/at+jwt"}


class AgentAccessToken(AccessToken):
    """A verified Agent token, carrying the User it acts for."""

    user: User


class ClerkOAuthTokenVerifier:
    async def verify_token(self, token: str) -> AgentAccessToken | None:
        # JWKS fetch and profile lookup are blocking calls.
        return await anyio.to_thread.run_sync(_verify, token)


def _verify(token: str) -> AgentAccessToken | None:
    try:
        signing_key = _jwks_client.get_signing_key_from_jwt(token)
        typ = jwt.get_unverified_header(token).get("typ")
        if not isinstance(typ, str) or typ.lower() not in _ACCESS_TOKEN_TYPES:
            return _reject("not an OAuth access token")
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=settings.CLERK_ISSUER,
            audience=settings.MCP_RESOURCE_URL,
            leeway=5,
            options={"require": ["exp", "iat", "iss", "sub", "aud"]},
        )
    except PyJWKClientConnectionError:
        # A JWKS outage is a server error, not a reason to send the Agent back to sign in.
        raise
    except (PyJWKClientError, PyJWTError) as exc:
        return _reject(type(exc).__name__)

    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        return _reject("missing sub")

    return AgentAccessToken(
        token=token,
        client_id=str(claims.get("client_id") or claims.get("azp") or ""),
        scopes=_scopes(claims),
        expires_at=claims["exp"],
        resource=settings.MCP_RESOURCE_URL,
        subject=sub,
        user=User(id=resolve_profile(sub), email=""),
    )


def _scopes(claims: dict) -> list[str]:
    scp = claims.get("scp")
    if isinstance(scp, list):
        return [str(s) for s in scp]
    scope = claims.get("scope")
    return scope.split() if isinstance(scope, str) else []


def _reject(reason: str) -> None:
    logger.warning("Rejected MCP bearer token: %s", reason)
    return None
