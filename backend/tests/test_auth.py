import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from jwt import PyJWKClientConnectionError, PyJWKClientError

import app.core.auth as auth_mod
from app.config import settings
from app.core.auth import get_current_user

ISSUER = settings.CLERK_ISSUER
AZP = settings.CLERK_AUTHORIZED_PARTIES.split(",")[0].strip()
CLERK_SUB = "user_2abcTEST"
PROFILE_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
NEW_PROFILE_ID = "11111111-2222-3333-4444-555555555555"
_MISSING = object()


@pytest.fixture
def private_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _patch_jwks(monkeypatch, private_key):
    signing_key = SimpleNamespace(key=private_key.public_key())
    monkeypatch.setattr(
        auth_mod._jwks_client,
        "get_signing_key_from_jwt",
        lambda _token: signing_key,
    )
    return private_key


@pytest.fixture
def rsa_signing_key(monkeypatch, private_key):
    return _patch_jwks(monkeypatch, private_key)


@pytest.fixture
def ec_signing_key(monkeypatch):
    return _patch_jwks(monkeypatch, ec.generate_private_key(ec.SECP256R1()))


def make_token(private_key, algorithm="RS256", **overrides):
    now = int(time.time())
    payload = {
        "sub": CLERK_SUB,
        "email": "user@example.com",
        "iss": ISSUER,
        "azp": AZP,
        "iat": now,
        "nbf": now - 1,
        "exp": now + 3600,
    }
    for key, value in overrides.items():
        if value is _MISSING:
            payload.pop(key, None)
        else:
            payload[key] = value
    return jwt.encode(payload, private_key, algorithm=algorithm)


def _credentials(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def _call(token: str):
    return get_current_user(credentials=_credentials(token))


class FakeClient:
    def __init__(self):
        self.profiles = []
        self.new_user_id = NEW_PROFILE_ID
        self.concurrent_insert = None

    def table(self, name):
        return FakeQuery(self, name)


class FakeQuery:
    def __init__(self, client, name):
        self.client = client
        self.name = name
        self.filters = {}
        self.pending_upsert = None

    def select(self, cols):
        self.columns = [col.strip() for col in cols.split(",")]
        return self

    def eq(self, col, value):
        self.filters[col] = value
        return self

    def upsert(self, json, *, on_conflict=None, ignore_duplicates=False):
        self.pending_upsert = (json, on_conflict, ignore_duplicates)
        return self

    def execute(self):
        if self.name != "profiles":
            return SimpleNamespace(data=[])
        if self.pending_upsert is not None:
            return SimpleNamespace(data=self._upsert(*self.pending_upsert))
        data = [
            {col: row[col] for col in self.columns if col in row}
            for row in self.client.profiles
            if all(row.get(col) == value for col, value in self.filters.items())
        ]
        return SimpleNamespace(data=data)

    def _upsert(self, values, on_conflict, ignore_duplicates):
        if self.client.concurrent_insert is not None:
            self.client.profiles.append(self.client.concurrent_insert.copy())
            self.client.concurrent_insert = None

        new_row = {"user_id": self.client.new_user_id, **values}
        for row in self.client.profiles:
            if on_conflict in new_row and row.get(on_conflict) == new_row[on_conflict]:
                if ignore_duplicates:
                    return []
                row.update(new_row)
                return [row.copy()]
        self.client.profiles.append(new_row)
        return [new_row.copy()]


@pytest.fixture
def profile_db(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(auth_mod, "get_service_client", lambda: client)
    return client


def test_valid_token_returns_existing_profile_unchanged(profile_db, rsa_signing_key):
    existing = {"clerk_user_id": CLERK_SUB, "user_id": PROFILE_ID}
    profile_db.profiles.append(existing.copy())

    user = _call(make_token(rsa_signing_key))

    assert user.id == PROFILE_ID
    assert user.email == "user@example.com"
    assert "access_token" not in user.model_dump()
    assert profile_db.profiles == [existing]


def test_missing_profile_is_created(profile_db, rsa_signing_key):
    user = _call(make_token(rsa_signing_key))

    assert user.id == NEW_PROFILE_ID
    assert profile_db.profiles == [{"clerk_user_id": CLERK_SUB, "user_id": user.id}]


def test_concurrent_profile_creation_preserves_winner(profile_db, rsa_signing_key):
    winner = {"clerk_user_id": CLERK_SUB, "user_id": PROFILE_ID}
    profile_db.concurrent_insert = winner

    user = _call(make_token(rsa_signing_key))

    assert user.id == PROFILE_ID
    assert profile_db.profiles == [winner]


def test_profile_lookup_skips_other_users(profile_db, rsa_signing_key):
    other = {"clerk_user_id": "user_other", "user_id": PROFILE_ID}
    profile_db.profiles.append(other.copy())

    user = _call(make_token(rsa_signing_key))

    assert user.id == NEW_PROFILE_ID
    assert len(profile_db.profiles) == 2
    assert other in profile_db.profiles
    assert {"clerk_user_id": CLERK_SUB, "user_id": user.id} in profile_db.profiles


def test_unresolved_profile_returns_internal_error(profile_db, rsa_signing_key):
    profile_db.new_user_id = None

    with pytest.raises(HTTPException) as exc:
        _call(make_token(rsa_signing_key))

    assert exc.value.status_code == 500
    assert exc.value.detail["error"]["code"] == "INTERNAL_ERROR"


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"email": _MISSING}, id="missing-email"),
        pytest.param({"iss": "https://other-issuer.example.com"}, id="wrong-issuer"),
        pytest.param({"iat": 1, "nbf": 1, "exp": 61}, id="expired"),
        pytest.param({"azp": _MISSING}, id="missing-azp"),
        pytest.param({"azp": "https://evil.example"}, id="unauthorized-azp"),
    ],
)
def test_invalid_token_claims_return_401(rsa_signing_key, overrides):
    with pytest.raises(HTTPException) as exc:
        _call(make_token(rsa_signing_key, **overrides))
    assert exc.value.status_code == 401
    assert exc.value.detail["error"]["code"] == "INVALID_TOKEN"


def test_es256_with_valid_clerk_claims_returns_401(ec_signing_key):
    token = make_token(ec_signing_key, algorithm="ES256")
    with pytest.raises(HTTPException) as exc:
        _call(token)
    assert exc.value.status_code == 401
    assert exc.value.detail["error"]["code"] == "INVALID_TOKEN"


def test_supabase_shaped_es256_token_returns_401(ec_signing_key):
    token = make_token(
        ec_signing_key,
        algorithm="ES256",
        aud="authenticated",
        iss="https://example.supabase.co/auth/v1",
        role="authenticated",
        azp=_MISSING,
    )
    with pytest.raises(HTTPException) as exc:
        _call(token)
    assert exc.value.status_code == 401
    assert exc.value.detail["error"]["code"] == "INVALID_TOKEN"


def test_jwks_unreachable_returns_5xx_not_401(monkeypatch, private_key):
    def boom(_token):
        raise PyJWKClientConnectionError("unable to fetch JWKS")

    monkeypatch.setattr(
        auth_mod._jwks_client,
        "get_signing_key_from_jwt",
        boom,
    )
    with pytest.raises(HTTPException) as exc:
        _call(make_token(private_key))
    assert exc.value.status_code >= 500
    assert exc.value.status_code != 401
    assert exc.value.detail["error"]["code"] != "INVALID_TOKEN"


def test_malformed_token_returns_401_not_500():
    # No JWKS patch: a malformed bearer must fail before any network/JWKS work.
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="garbage")
    with pytest.raises(HTTPException) as exc:
        get_current_user(creds)
    assert exc.value.status_code == 401
    assert exc.value.detail["error"]["code"] == "INVALID_TOKEN"


def test_unknown_kid_returns_401_not_503(monkeypatch, private_key):
    def raise_lookup(_token):
        raise PyJWKClientError('Unable to find a signing key that matches: "kid"')

    monkeypatch.setattr(
        auth_mod._jwks_client, "get_signing_key_from_jwt", raise_lookup
    )
    with pytest.raises(HTTPException) as exc:
        _call(make_token(private_key))
    assert exc.value.status_code == 401
    assert exc.value.detail["error"]["code"] == "INVALID_TOKEN"
