"""Which bearer tokens `/mcp` accepts: Clerk OAuth access tokens issued for this
MCP server, and nothing else."""

import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt import PyJWKClientConnectionError, PyJWKClientError

import app.core.auth as core_auth
import app.mcp_server.auth as mcp_auth
from app.config import settings
from app.mcp_server.auth import ClerkOAuthTokenVerifier

RESOURCE = settings.MCP_RESOURCE_URL
CLERK_SUB = "user_2agentTEST"
PROFILE_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
_MISSING = object()


@pytest.fixture
def private_key(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    signing_key = SimpleNamespace(key=key.public_key())
    monkeypatch.setattr(core_auth._jwks_client, "get_signing_key_from_jwt", lambda _t: signing_key)
    return key


@pytest.fixture(autouse=True)
def profiles(monkeypatch):
    resolved = []

    def resolve(clerk_id):
        resolved.append(clerk_id)
        return PROFILE_ID

    monkeypatch.setattr(mcp_auth, "resolve_profile", resolve)
    return resolved


def oauth_token(private_key, typ="at+jwt", **overrides):
    now = int(time.time())
    payload = {
        "iss": settings.CLERK_ISSUER,
        "sub": CLERK_SUB,
        "aud": [RESOURCE],
        "client_id": "agent-client-id",
        "azp": "agent-client-id",
        "scp": ["profile", "email"],
        "jti": "oat_123",
        "iat": now,
        "exp": now + 3600,
    }
    for key, value in overrides.items():
        if value is _MISSING:
            payload.pop(key, None)
        else:
            payload[key] = value
    return jwt.encode(payload, private_key, algorithm="RS256", headers={"typ": typ})


def web_session_token(private_key):
    now = int(time.time())
    payload = {
        "iss": settings.CLERK_ISSUER,
        "sub": CLERK_SUB,
        "email": "user@example.com",
        "azp": settings.CLERK_AUTHORIZED_PARTIES.split(",")[0],
        "iat": now,
        "nbf": now - 1,
        "exp": now + 3600,
    }
    return jwt.encode(payload, private_key, algorithm="RS256", headers={"typ": "JWT"})


async def verify(token):
    return await ClerkOAuthTokenVerifier().verify_token(token)


@pytest.mark.asyncio
@pytest.mark.parametrize("typ", ["at+jwt", "application/at+jwt"])
async def test_oauth_token_for_this_server_maps_to_the_users_profile(private_key, profiles, typ):
    access = await verify(oauth_token(private_key, typ=typ))

    assert access is not None
    assert access.user.id == PROFILE_ID
    assert access.client_id == "agent-client-id"
    assert access.scopes == ["profile", "email"]
    assert access.resource == RESOURCE
    assert profiles == [CLERK_SUB]


@pytest.mark.asyncio
async def test_audience_may_be_a_single_string(private_key):
    assert await verify(oauth_token(private_key, aud=RESOURCE)) is not None


@pytest.mark.asyncio
async def test_web_session_token_is_rejected(private_key, profiles):
    assert await verify(web_session_token(private_key)) is None
    assert profiles == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "overrides",
    [
        {"aud": ["https://other.example.com/mcp"]},
        {"aud": _MISSING},
        {"iss": "https://evil.example.com"},
        {"exp": int(time.time()) - 60},
        {"sub": _MISSING},
        {"sub": "  "},
    ],
    ids=["wrong-audience", "no-audience", "wrong-issuer", "expired", "no-sub", "blank-sub"],
)
async def test_invalid_oauth_token_is_rejected(private_key, profiles, overrides):
    assert await verify(oauth_token(private_key, **overrides)) is None
    assert profiles == []


@pytest.mark.asyncio
async def test_token_with_wrong_typ_is_rejected(private_key):
    assert await verify(oauth_token(private_key, typ="JWT")) is None


@pytest.mark.asyncio
async def test_token_signed_by_another_key_is_rejected(private_key):
    stranger = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    assert await verify(oauth_token(stranger)) is None


@pytest.mark.asyncio
async def test_garbage_and_unknown_kid_are_rejected(monkeypatch):
    def unknown_kid(_token):
        raise PyJWKClientError("Unable to find a signing key")

    monkeypatch.setattr(core_auth._jwks_client, "get_signing_key_from_jwt", unknown_kid)

    assert await verify("not-a-jwt") is None


@pytest.mark.asyncio
async def test_jwks_outage_is_an_error_not_a_rejected_token(monkeypatch):
    def outage(_token):
        raise PyJWKClientConnectionError("down")

    monkeypatch.setattr(core_auth._jwks_client, "get_signing_key_from_jwt", outage)

    with pytest.raises(PyJWKClientConnectionError):
        await verify("any-token")
