"""The Basar MCP server: Streamable HTTP at `/mcp`, signed in with Clerk OAuth."""

from urllib.parse import urlparse

from fastapi import FastAPI
from mcp.server.auth.provider import TokenVerifier
from mcp.server.auth.routes import build_resource_metadata_url
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl

from app.config import settings
from app.mcp_server import brand_tools, generation_tools
from app.mcp_server.generation_tools import GenerationRuntime


def build_mcp_server(
    token_verifier: TokenVerifier, generation_runtime: GenerationRuntime | None = None
) -> FastMCP:
    """A fresh server. Its session manager runs once, so each app needs its own.

    Each tool module has a `register(mcp, ...)` that defines its tools. The
    Generation tools take a GenerationRuntime; tests pass one with a fake
    Provider and a short wait.
    """
    mcp = FastMCP(
        "Basar",
        stateless_http=True,
        json_response=True,
        token_verifier=token_verifier,
        auth=AuthSettings(
            issuer_url=settings.CLERK_ISSUER,
            resource_server_url=settings.MCP_RESOURCE_URL,
            # The token verifier checks the audience itself.
            validate_token_resource=False,
        ),
        # Requests arrive through the Next.js proxy with the public Host, and
        # every call needs a bearer token, so the localhost-only Host check is off.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    brand_tools.register(mcp)
    generation_tools.register(mcp, generation_runtime or GenerationRuntime())
    return mcp


def mount_mcp(app: FastAPI, mcp: FastMCP) -> None:
    """Serve `/mcp` and its protected resource metadata, outside `/api` (ADR 0001).

    Only these two paths are routed, so every other path keeps FastAPI's 404
    and 405. The app's lifespan must run `mcp.session_manager.run()`.
    """
    mcp_app = mcp.streamable_http_app()
    app.add_route(mcp.settings.streamable_http_path, mcp_app, include_in_schema=False)
    app.add_api_route(
        _metadata_path(), protected_resource_metadata, methods=["GET"], include_in_schema=False
    )


async def protected_resource_metadata() -> dict:
    """RFC 9728 metadata naming Clerk as the authorization server.

    Served here rather than by the SDK, which adds a trailing slash to the
    issuer; strict clients compare it as a string with Clerk's own issuer.
    """
    return {
        "resource": settings.MCP_RESOURCE_URL,
        "authorization_servers": [settings.CLERK_ISSUER],
        "bearer_methods_supported": ["header"],
    }


def _metadata_path() -> str:
    """The same path the 401 challenge points to."""
    return urlparse(str(build_resource_metadata_url(AnyHttpUrl(settings.MCP_RESOURCE_URL)))).path
