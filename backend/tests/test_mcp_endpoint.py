"""The `/mcp` endpoint as an Agent sees it, driven by an in-process MCP client."""

from types import SimpleNamespace

import httpx
import pytest

import app.mcp_server.auth as mcp_auth
from app.core.auth import User
from tests.fakes import FakeSupabase
from tests.mcp_support import agent_session, connect_agent, running_app

ALICE = User(id="user-alice", email="")
BOB = User(id="user-bob", email="")

PRM_PATH = "/.well-known/oauth-protected-resource/mcp"


@pytest.fixture
def db():
    return FakeSupabase()


@pytest.mark.asyncio
async def test_mcp_without_token_is_401_pointing_at_resource_metadata(db):
    async with running_app(db) as http:
        response = await http.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})

    assert response.status_code == 401
    challenge = response.headers["WWW-Authenticate"]
    assert challenge.startswith("Bearer ")
    assert 'resource_metadata="https://basar.example.com/.well-known/oauth-protected-resource/mcp"' in challenge


@pytest.mark.asyncio
@pytest.mark.parametrize("path", [PRM_PATH, "/.well-known/oauth-protected-resource"])
async def test_protected_resource_metadata_names_clerk_as_authorization_server(db, path):
    async with running_app(db) as http:
        response = await http.get(path)

    assert response.status_code == 200
    metadata = response.json()
    assert metadata["resource"] == "https://basar.example.com/mcp"
    # Exactly Clerk's issuer, so strict clients match it against Clerk's own metadata.
    assert metadata["authorization_servers"] == ["https://clerk.example.com"]
    assert metadata["bearer_methods_supported"] == ["header"]


# Older MCP clients look for authorization server metadata on the resource's own host.

CLERK_AS_METADATA_URL = "https://clerk.example.com/.well-known/oauth-authorization-server"
CLERK_AS_METADATA = {
    "issuer": "https://clerk.example.com",
    "authorization_endpoint": "https://clerk.example.com/oauth/authorize",
    "token_endpoint": "https://clerk.example.com/oauth/token",
    "registration_endpoint": "https://clerk.example.com/oauth/register",
    "jwks_uri": "https://clerk.example.com/.well-known/jwks.json",
    "code_challenge_methods_supported": ["S256"],
}


@pytest.fixture
def clerk(monkeypatch):
    """Serves Clerk's authorization server metadata from `clerk.reply`; counts the fetches."""
    state = SimpleNamespace(reply=httpx.Response(200, json=CLERK_AS_METADATA), requests=[])

    def handle(request: httpx.Request) -> httpx.Response:
        state.requests.append(request)
        if isinstance(state.reply, Exception):
            raise state.reply
        return state.reply

    monkeypatch.setattr(mcp_auth, "_clerk_http", httpx.Client(transport=httpx.MockTransport(handle)))
    monkeypatch.setattr(mcp_auth, "_authorization_server_metadata", None)
    return state


@pytest.mark.asyncio
async def test_authorization_server_metadata_is_clerks_fetched_once(db, clerk):
    async with running_app(db) as http:
        first = await http.get("/.well-known/oauth-authorization-server")
        second = await http.get("/.well-known/oauth-authorization-server")

    assert first.status_code == second.status_code == 200
    assert first.json() == second.json() == CLERK_AS_METADATA
    assert [str(r.url) for r in clerk.requests] == [CLERK_AS_METADATA_URL]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [httpx.ConnectError("down"), httpx.Response(500, text="oops"), httpx.Response(200, text="<html>")],
    ids=["unreachable", "server-error", "not-json"],
)
async def test_authorization_server_metadata_is_502_when_clerk_fails(db, clerk, failure):
    clerk.reply = failure

    async with running_app(db) as http:
        response = await http.get("/.well-known/oauth-authorization-server")

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "AUTHORIZATION_SERVER_UNAVAILABLE"


@pytest.mark.asyncio
async def test_unknown_token_is_401(db):
    async with running_app(db, {"alice-token": ALICE}) as http:
        response = await http.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={"Authorization": "Bearer someone-elses-token"},
        )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_brands_returns_only_the_signed_in_users_brands(db):
    db.add_brand(ALICE.id, "Acme", logo_path="brands/acme/logo.png")
    db.add_brand(BOB.id, "Bob Co")

    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("list_brands", {})

    assert not result.isError
    brands = result.structuredContent["result"]
    assert [b["name"] for b in brands] == ["Acme"]
    assert brands[0]["kit_status"] == "not_started"
    assert brands[0]["logo_url"].startswith(
        "http://127.0.0.1:54321/storage/v1/object/public/brand-assets/brands/acme/logo.png"
    )


@pytest.mark.asyncio
async def test_each_token_acts_as_its_own_user(db):
    db.add_brand(ALICE.id, "Acme")
    db.add_brand(BOB.id, "Bob Co")

    async with (
        running_app(db, {"alice-token": ALICE, "bob-token": BOB}) as http,
        agent_session(http, "bob-token") as agent,
    ):
        result = await agent.call_tool("list_brands", {})

    assert [b["name"] for b in result.structuredContent["result"]] == ["Bob Co"]


@pytest.mark.asyncio
async def test_get_brand_returns_the_users_brand(db):
    brand = db.add_brand(ALICE.id, "Acme")

    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("get_brand", {"brand_id": brand["id"]})

    assert not result.isError
    assert result.structuredContent["id"] == brand["id"]
    assert result.structuredContent["name"] == "Acme"
    assert result.structuredContent["kit_status"] == "not_started"


@pytest.mark.asyncio
async def test_another_users_brand_reads_as_not_found(db):
    bobs = db.add_brand(BOB.id, "Bob Co")

    async with connect_agent(db, ALICE) as agent:
        other = await agent.call_tool("get_brand", {"brand_id": bobs["id"]})
        missing = await agent.call_tool("get_brand", {"brand_id": "00000000-0000-0000-0000-000000000000"})

    assert other.isError and missing.isError
    assert other.content[0].text == missing.content[0].text
    assert "BRAND_NOT_FOUND: Brand not found" in other.content[0].text


@pytest.mark.asyncio
async def test_tool_list_is_the_v1_tool_set(db):
    async with connect_agent(db, ALICE) as agent:
        tools = await agent.list_tools()

    assert {t.name for t in tools.tools} == {
        "list_brands",
        "get_brand",
        "create_brand",
        "rename_brand",
        "get_brand_kit",
        "update_brand_kit",
        "list_generation_options",
        "generate_image",
        "generate_video",
        "get_generation",
        "list_generations",
        "delete_generation",
    }


@pytest.mark.asyncio
async def test_unexpected_failure_is_a_tool_error_without_internals(db, monkeypatch):
    def broken_table(_name):
        raise RuntimeError("connection string postgres://secret")

    monkeypatch.setattr(db, "table", broken_table)

    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("list_brands", {})

    assert result.isError
    assert "INTERNAL_ERROR" in result.content[0].text
    assert "secret" not in result.content[0].text
