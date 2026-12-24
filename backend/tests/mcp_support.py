"""Drive the `/mcp` endpoint in process, as an Agent would.

`running_app` builds a fresh FastAPI app whose MCP token check is a fake that
maps bearer tokens to Users, points the tools at a FakeSupabase, and runs the
app's lifespan, which scans no Generations unless told how. A GenerationRuntime swaps
in a test Provider, background runner and get_generation wait. `agent_session` opens
an initialized MCP client session on it. `connect_agent` does both for the common
case of one signed-in User.
"""

from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import patch

import httpx
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.core.auth import User
from app.main import create_app
from app.mcp_server import auth
from app.mcp_server.auth import AgentAccessToken
from app.mcp_server.generation_tools import GenerationRuntime
from app.mcp_server.server import build_mcp_server
from tests.fakes import FakeSupabase

BASE_URL = "http://testserver"


class FakeTokenVerifier:
    """Accepts exactly the tokens it was given, each as its User."""

    def __init__(self, users_by_token: dict[str, User]):
        self.users_by_token = users_by_token

    async def verify_token(self, token: str) -> AgentAccessToken | None:
        user = self.users_by_token.get(token)
        if user is None:
            return None
        return AgentAccessToken(token=token, client_id="test-agent", scopes=[], user=user)


async def no_generations_to_scan() -> None:
    """For an app under test, whose database and Provider would be the real ones."""


@asynccontextmanager
async def running_app(
    db: FakeSupabase,
    users_by_token: dict[str, User] | None = None,
    generation_runtime: GenerationRuntime | None = None,
    keep_scanning: Callable[[], Coroutine[Any, Any, None]] = no_generations_to_scan,
) -> AsyncIterator[httpx.AsyncClient]:
    server = build_mcp_server(
        token_verifier=FakeTokenVerifier(users_by_token or {}),
        generation_runtime=generation_runtime,
    )
    app = create_app(mcp_server=server, keep_scanning=keep_scanning)
    with patch.object(auth, "get_service_client", lambda: db):
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as http:
                yield http


@asynccontextmanager
async def agent_session(http: httpx.AsyncClient, token: str) -> AsyncIterator[ClientSession]:
    http.headers["Authorization"] = f"Bearer {token}"
    async with (
        streamable_http_client(f"{BASE_URL}/mcp", http_client=http) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        yield session


@asynccontextmanager
async def connect_agent(
    db: FakeSupabase, user: User, generation_runtime: GenerationRuntime | None = None
) -> AsyncIterator[ClientSession]:
    async with (
        running_app(db, {"agent-token": user}, generation_runtime) as http,
        agent_session(http, "agent-token") as session,
    ):
        yield session
