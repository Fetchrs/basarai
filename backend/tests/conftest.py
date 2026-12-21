import os
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

# Set required env vars before importing the app
os.environ.setdefault("SUPABASE_URL", "http://127.0.0.1:54321")
os.environ.setdefault("SUPABASE_SECRET_KEY", "test-secret-key")
os.environ.setdefault("CLERK_ISSUER", "https://clerk.example.com")
os.environ.setdefault(
    "CLERK_AUTHORIZED_PARTIES",
    "http://localhost:3000,http://localhost:3001",
)
os.environ.setdefault("MCP_RESOURCE_URL", "https://basar.example.com/mcp")

import app.core.auth as core_auth  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def private_key(monkeypatch):
    """An RSA key that the Clerk token check accepts as the issuer's signing key."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    signing_key = SimpleNamespace(key=key.public_key())
    monkeypatch.setattr(core_auth._jwks_client, "get_signing_key_from_jwt", lambda _t: signing_key)
    return key
