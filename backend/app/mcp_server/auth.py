"""Agent sign-in: Clerk OAuth access tokens mapped to the web app's User.

Only OAuth access tokens issued for this MCP server are accepted, in either of
the formats Clerk can issue. A JWT is verified locally and told apart from web
session tokens by its `typ` header; an opaque `oat_...` token is checked with
Clerk's Backend API. Both must name MCP_RESOURCE_URL as their audience. Their
`azp` is the Agent's client id, so the web rule on authorized parties does not
apply here, and that rule is left untouched.
"""

import logging
import time

import anyio
import httpx
from jwt import PyJWKClientConnectionError, PyJWKClientError, PyJWTError, get_unverified_header
from mcp.server.auth.provider import AccessToken

from app.config import settings
from app.core.auth import User, decode_clerk_jwt, resolve_profile

logger = logging.getLogger(__name__)

# RFC 9068 access token types; Clerk session tokens are typ "JWT".
_ACCESS_TOKEN_TYPES = {"at+jwt", "application/at+jwt"}
_OPAQUE_TOKEN_PREFIX = "oat_"
_CLERK_VERIFY_URL = "https://api.clerk.com/oauth_applications/access_tokens/verify"

# Calls to Clerk run in worker threads; 30 s covers a slow Clerk without hanging an Agent.
_clerk_http = httpx.Client(timeout=30.0)

# Clerk's authorization server metadata, with the monotonic time it was fetched.
_authorization_server_metadata: tuple[float, dict] | None = None
_METADATA_CACHE_SECONDS = 3600


class AgentAccessToken(AccessToken):
    """A verified Agent token, carrying the User it acts for."""

    user: User


class ClerkOAuthTokenVerifier:
    async def verify_token(self, token: str) -> AgentAccessToken | None:
        # JWKS fetch, the Clerk API call and the profile lookup are blocking calls.
        return await anyio.to_thread.run_sync(_verify, token)


def _verify(token: str) -> AgentAccessToken | None:
    if token.startswith(_OPAQUE_TOKEN_PREFIX):
        return _verify_opaque(token)
    return _verify_jwt(token)


def _verify_jwt(token: str) -> AgentAccessToken | None:
    try:
        claims = decode_clerk_jwt(
            token,
            audience=settings.MCP_RESOURCE_URL,
            require=["exp", "iat", "iss", "sub", "aud"],
        )
        typ = get_unverified_header(token).get("typ")
        if not isinstance(typ, str) or typ.lower() not in _ACCESS_TOKEN_TYPES:
            return _reject("not an OAuth access token")
    except PyJWKClientConnectionError:
        # A JWKS outage is a server error, not a reason to send the Agent back to sign in.
        raise
    except (PyJWKClientError, PyJWTError) as exc:
        return _reject(type(exc).__name__)

    return _access_token(
        token,
        subject=claims.get("sub"),
        client_id=claims.get("client_id") or claims.get("azp"),
        scopes=_jwt_scopes(claims),
        expires_at=claims["exp"],
    )


def _verify_opaque(token: str) -> AgentAccessToken | None:
    """Ask Clerk about an opaque token. It reports revocation at once, unlike a JWT.

    Clerk unreachable or failing is raised as a server error, like a JWKS outage.
    """
    if not settings.CLERK_SECRET_KEY:
        return _reject("opaque token, but CLERK_SECRET_KEY is not set")
    response = _clerk_http.post(
        _CLERK_VERIFY_URL,
        headers={"Authorization": f"Bearer {settings.CLERK_SECRET_KEY}"},
        json={"access_token": token},
    )
    if response.status_code >= 500:
        response.raise_for_status()
    if response.status_code != 200:
        return _reject(f"Clerk answered {response.status_code}")

    found = response.json()
    if found.get("revoked") or found.get("expired"):
        return _reject("revoked or expired")
    if settings.MCP_RESOURCE_URL not in _as_list(found.get("aud")):
        return _reject("wrong audience")
    scopes = found.get("scopes")
    return _access_token(
        token,
        subject=found.get("subject"),
        client_id=found.get("client_id"),
        scopes=[str(s) for s in scopes] if isinstance(scopes, list) else [],
        # Clerk checks expiry on every call, above.
        expires_at=None,
    )


def _access_token(
    token: str,
    *,
    subject: object,
    client_id: object,
    scopes: list[str],
    expires_at: int | None,
) -> AgentAccessToken | None:
    if not isinstance(subject, str) or not subject.strip():
        return _reject("missing subject")
    return AgentAccessToken(
        token=token,
        client_id=str(client_id or ""),
        scopes=scopes,
        expires_at=expires_at,
        resource=settings.MCP_RESOURCE_URL,
        subject=subject,
        user=User(id=resolve_profile(subject), email=""),
    )


def _jwt_scopes(claims: dict) -> list[str]:
    scp = claims.get("scp")
    if isinstance(scp, list):
        return [str(s) for s in scp]
    scope = claims.get("scope")
    return scope.split() if isinstance(scope, str) else []


def _as_list(value: object) -> list:
    if isinstance(value, list):
        return value
    return [value] if value is not None else []


def authorization_server_metadata() -> dict:
    """Clerk's RFC 8414 metadata, fetched once an hour.

    Older MCP clients look for it on the MCP server's own host. Raises
    httpx.HTTPError when Clerk can't be reached or fails, ValueError when it
    answers with something other than a JSON object.
    """
    global _authorization_server_metadata
    if _authorization_server_metadata is not None:
        fetched_at, metadata = _authorization_server_metadata
        if time.monotonic() - fetched_at < _METADATA_CACHE_SECONDS:
            return metadata
    response = _clerk_http.get(f"{settings.CLERK_ISSUER}/.well-known/oauth-authorization-server")
    response.raise_for_status()
    metadata = response.json()
    if not isinstance(metadata, dict):
        raise ValueError("Clerk's authorization server metadata is not a JSON object")
    _authorization_server_metadata = (time.monotonic(), metadata)
    return metadata


def _reject(reason: str) -> None:
    logger.warning("Rejected MCP bearer token: %s", reason)
    return None
