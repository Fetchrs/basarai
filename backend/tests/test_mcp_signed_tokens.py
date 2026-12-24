"""`/mcp` end to end with the real Clerk token check: a signed OAuth access token
reaches the tools, bad tokens get the MCP sign-in challenge, and the stateless
server handles repeated and concurrent calls."""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx
import pytest

from app.config import settings
from app.main import create_app
from app.mcp_server import auth
from app.mcp_server.auth import ClerkOAuthTokenVerifier
from app.mcp_server.server import build_mcp_server
from tests.fakes import FakeSupabase
from tests.mcp_support import BASE_URL, agent_session, no_generations_to_scan
from tests.test_mcp_auth import (  # noqa: F401  (pytest fixtures)
    PROFILE_ID,
    oauth_token,
    profiles,
    web_session_token,
)

_resource = urlsplit(settings.MCP_RESOURCE_URL)
# RFC 9728: the metadata URL inserts the well-known segment before the resource path.
PRM_URL = f"{_resource.scheme}://{_resource.netloc}/.well-known/oauth-protected-resource{_resource.path}"


@asynccontextmanager
async def clerk_protected_app(db: FakeSupabase):
    app = create_app(
        mcp_server=build_mcp_server(token_verifier=ClerkOAuthTokenVerifier()),
        keep_scanning=no_generations_to_scan,
    )
    with patch.object(auth, "get_service_client", lambda: db):
        async with app.router.lifespan_context(app):
            yield app


def client_for(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE_URL)


@pytest.fixture
def db():
    database = FakeSupabase()
    database.add_brand(PROFILE_ID, "Acme")
    database.add_brand("someone-else", "Other Co")
    return database


@pytest.mark.asyncio
async def test_signed_clerk_token_reaches_the_tools_as_its_user(db, private_key):
    async with (
        clerk_protected_app(db) as app,
        client_for(app) as http,
        agent_session(http, oauth_token(private_key)) as agent,
    ):
        result = await agent.call_tool("list_brands", {})

    assert not result.isError
    assert [b["name"] for b in result.structuredContent["result"]] == ["Acme"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_token",
    [
        None,
        lambda key: oauth_token(key, exp=1),
        lambda key: oauth_token(key, aud=["https://other.example.com/mcp"]),
        web_session_token,
    ],
    ids=["missing", "expired", "wrong-audience", "web-session-token"],
)
async def test_bad_token_gets_the_sign_in_challenge(db, private_key, make_token):
    headers = {} if make_token is None else {"Authorization": f"Bearer {make_token(private_key)}"}

    async with clerk_protected_app(db) as app, client_for(app) as http:
        response = await http.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={**headers, "Accept": "application/json, text/event-stream"},
        )

    assert response.status_code == 401
    challenge = response.headers["www-authenticate"]
    assert challenge.startswith("Bearer ")
    assert f'resource_metadata="{PRM_URL}"' in challenge


@pytest.mark.asyncio
async def test_repeated_calls_and_sessions_keep_working(db, private_key):
    token = oauth_token(private_key)

    async with clerk_protected_app(db) as app, client_for(app) as http:
        for _ in range(2):
            async with agent_session(http, token) as agent:
                for _ in range(3):
                    result = await agent.call_tool("list_brands", {})
                    assert [b["name"] for b in result.structuredContent["result"]] == ["Acme"]


@pytest.mark.asyncio
async def test_concurrent_sessions_each_get_their_answer(db, private_key):
    token = oauth_token(private_key)

    async with clerk_protected_app(db) as app:

        async def one_agent():
            async with client_for(app) as http, agent_session(http, token) as agent:
                result = await agent.call_tool("list_brands", {})
                return [b["name"] for b in result.structuredContent["result"]]

        answers = await asyncio.gather(*(one_agent() for _ in range(8)))

    assert answers == [["Acme"]] * 8
