import asyncio
from collections.abc import Callable, Coroutine
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from mcp.server.fastmcp import FastMCP

from app.config import settings
from app.core.supabase import get_service_client
from app.mcp_server.auth import ClerkOAuthTokenVerifier
from app.mcp_server.server import build_mcp_server, mount_mcp
from app.routers import admin, brands, generations, health, keys, kit, me
from app.services import generations as generation_service


async def _keep_scanning() -> None:
    await generation_service.keep_scanning_generations(get_service_client())


def create_app(
    mcp_server: FastMCP | None = None,
    keep_scanning: Callable[[], Coroutine[Any, Any, None]] = _keep_scanning,
) -> FastAPI:
    """The API. `keep_scanning` runs in the background while the app does; tests pass their own."""
    mcp_server = mcp_server or build_mcp_server(ClerkOAuthTokenVerifier())

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async with mcp_server.session_manager.run():
            # In the background, so a slow database does not hold up the health check.
            scanning = asyncio.create_task(keep_scanning())
            try:
                yield
            finally:
                scanning.cancel()

    app = FastAPI(
        title="Basar AI API",
        description="API for Basar AI - Brand Management Platform",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router, tags=["health"])
    app.include_router(me.router, tags=["account"])
    app.include_router(admin.router)
    app.include_router(brands.router)
    app.include_router(keys.router)
    app.include_router(kit.router)
    app.include_router(generations.router)
    app.include_router(generations.options_router)

    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, request_validation_exception_handler)
    app.add_api_route("/", root, methods=["GET"])

    mount_mcp(app, mcp_server)

    return app


async def http_exception_handler(request: Request, exc: HTTPException):
    if isinstance(exc.detail, dict) and "error" in exc.detail:
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.detail,
            headers=getattr(exc, "headers", None),
        )
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=getattr(exc, "headers", None),
    )


async def request_validation_exception_handler(
    request: Request, exc: RequestValidationError
):
    errors = exc.errors()
    field_error = next(
        (
            error["msg"].removeprefix("Value error, ")
            for error in errors
            if any(part in ("name", "key") for part in error.get("loc", []))
        ),
        None,
    )
    message = field_error or "Invalid request payload"
    return JSONResponse(
        status_code=400,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": message,
                "request_id": str(uuid4()),
            }
        },
    )


async def root():
    return {
        "message": "Basar AI API",
        "version": "0.1.0",
        "status": "running",
    }


app = create_app()
