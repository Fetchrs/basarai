"""Brand tools."""

from uuid import UUID

from mcp.server.fastmcp import FastMCP

from app.mcp_server.tooling import call_service
from app.models.brand import BrandListItem, BrandResponse
from app.services import brands


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    async def list_brands() -> list[BrandListItem]:
        """List your Brands, newest first, with each Brand's Logo URL and Brand Kit status.

        Brand Kit status is not_started, in_progress or complete. Only a complete
        Brand Kit is applied to Generations.
        """
        return await call_service(lambda db, user: brands.list_brands(db, user))

    @mcp.tool()
    async def get_brand(brand_id: UUID) -> BrandResponse:
        """Read one of your Brands: name, Logo URL and Brand Kit status."""
        return await call_service(lambda db, user: brands.get_brand(db, user, brand_id))
