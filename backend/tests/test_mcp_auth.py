"""Which bearer tokens `/mcp` accepts: Clerk OAuth access tokens issued for this
MCP server, and nothing else."""

import json
import time
from types import SimpleNamespace

import httpx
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


# Opaque Clerk OAuth tokens (`oat_...`), checked with Clerk's Backend API.

CLERK_VERIFY_URL = "https://api.clerk.com/oauth_applications/access_tokens/verify"
OPAQUE_TOKEN = "oat_opaque123"


def clerk_verify_response(**overrides) -> dict:
    """Shaped like Clerk's POST /oauth_applications/access_tokens/verify response."""
    body = {
        "object": "clerk_idp_oauth_access_token",
        "id": "oat_id_123",
        "client_id": "agent-client-id",
        "subject": CLERK_SUB,
        "scopes": ["profile", "email"],
        "revoked": False,
        "revocation_reason": None,
        "expired": False,
        "expiration": int(time.time() + 3600) * 1000,
        "aud": [RESOURCE],
        "created_at": int(time.time()) * 1000,
        "updated_at": int(time.time()) * 1000,
    }
    for key, value in overrides.items():
        if value is _MISSING:
            body.pop(key, None)
        else:
            body[key] = value
    return body


@pytest.fixture
def clerk_api(monkeypatch):
    """Answers Clerk's verify endpoint from `clerk_api.reply`; records what was sent."""
    monkeypatch.setattr(settings, "CLERK_SECRET_KEY", "sk_test_backend")
    state = SimpleNamespace(reply=httpx.Response(200, json=clerk_verify_response()), requests=[])

    def handle(request: httpx.Request) -> httpx.Response:
        state.requests.append(request)
        if isinstance(state.reply, Exception):
            raise state.reply
        return state.reply

    monkeypatch.setattr(mcp_auth, "_clerk_http", httpx.Client(transport=httpx.MockTransport(handle)))
    return state


@pytest.mark.asyncio
async def test_opaque_token_is_verified_with_clerk_and_maps_to_the_users_profile(
    clerk_api, profiles
):
    access = await verify(OPAQUE_TOKEN)

    assert access is not None
    assert access.user.id == PROFILE_ID
    assert access.client_id == "agent-client-id"
    assert access.scopes == ["profile", "email"]
    assert access.resource == RESOURCE
    assert profiles == [CLERK_SUB]
    [sent] = clerk_api.requests
    assert str(sent.url) == CLERK_VERIFY_URL
    assert sent.headers["Authorization"] == "Bearer sk_test_backend"
    assert json.loads(sent.content) == {"access_token": OPAQUE_TOKEN}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "overrides",
    [
        {"revoked": True},
        {"expired": True},
        {"aud": ["https://other.example.com/mcp"]},
        {"aud": _MISSING},
        {"subject": _MISSING},
        {"subject": "  "},
    ],
    ids=["revoked", "expired", "wrong-audience", "no-audience", "no-subject", "blank-subject"],
)
async def test_opaque_token_clerk_does_not_vouch_for_is_rejected(clerk_api, profiles, overrides):
    clerk_api.reply = httpx.Response(200, json=clerk_verify_response(**overrides))

    assert await verify(OPAQUE_TOKEN) is None
    assert profiles == []


@pytest.mark.asyncio
async def test_opaque_token_unknown_to_clerk_is_rejected(clerk_api, profiles):
    clerk_api.reply = httpx.Response(
        404, json={"errors": [{"code": "resource_not_found", "message": "not found"}]}
    )

    assert await verify(OPAQUE_TOKEN) is None
    assert profiles == []


@pytest.mark.asyncio
async def test_opaque_token_is_rejected_without_a_clerk_secret_key(clerk_api, monkeypatch):
    monkeypatch.setattr(settings, "CLERK_SECRET_KEY", "")

    assert await verify(OPAQUE_TOKEN) is None
    assert clerk_api.requests == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [httpx.ConnectError("down"), httpx.Response(503, json={"errors": []})],
    ids=["unreachable", "server-error"],
)
async def test_clerk_outage_is_an_error_not_a_rejected_token(clerk_api, failure):
    clerk_api.reply = failure

    with pytest.raises(httpx.HTTPError):
        await verify(OPAQUE_TOKEN)
