"""What every MCP tool needs: the signed-in User, the Supabase client, and
service errors turned into tool errors.

A tool body is one `call_service` with a function of (client, user):

    @mcp.tool()
    async def get_brand(brand_id: UUID) -> BrandResponse:
        return await call_service(lambda db, user: brands.get_brand(db, user, brand_id))
"""

import logging
from contextlib import contextmanager
from typing import Awaitable, Callable, Iterator, TypeVar

import anyio
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.fastmcp.exceptions import ToolError
from supabase import Client

from app.core.auth import User
from app.core.supabase import get_service_client
from app.mcp_server.auth import AgentAccessToken
from app.services.errors import DomainError

logger = logging.getLogger(__name__)

T = TypeVar("T")


def current_user() -> User:
    """The User the calling Agent signed in as. `/mcp` rejects calls without one."""
    token = get_access_token()
    if not isinstance(token, AgentAccessToken):
        raise ToolError("Not signed in")
    return token.user


@contextmanager
def domain_errors_as_tool_errors() -> Iterator[None]:
    """Service errors become tool errors the Agent can act on; anything else is
    logged and reported without its details."""
    try:
        yield
    except DomainError as exc:
        raise ToolError(f"{exc.code}: {exc.message}") from exc
    except ToolError:
        raise
    except Exception as exc:
        logger.exception("MCP tool failed")
        raise ToolError("INTERNAL_ERROR: Something went wrong. Please try again.") from exc


async def call_service(fn: Callable[[Client, User], T]) -> T:
    """Run a sync service call for the current User off the event loop."""
    user = current_user()
    client = get_service_client()
    with domain_errors_as_tool_errors():
        return await anyio.to_thread.run_sync(lambda: fn(client, user))


async def call_async_service(fn: Callable[[Client, User], Awaitable[T]]) -> T:
    """Await an async service call for the current User, such as starting a Generation."""
    user = current_user()
    client = get_service_client()
    with domain_errors_as_tool_errors():
        return await fn(client, user)
