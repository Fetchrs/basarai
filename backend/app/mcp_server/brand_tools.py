"""Brand and Brand Kit tools."""

from typing import Annotated
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from app.mcp_server.auth import call_service
from app.models.brand import (
    BRAND_NAME_MAX_LENGTH,
    BRAND_NAME_MIN_LENGTH,
    BrandListItem,
    BrandResponse,
)
from app.models.kit import (
    AUDIENCE_MAX_LENGTH,
    AUDIENCE_MIN_LENGTH,
    AVOID_WORDS_MAX_LENGTH,
    MAX_COLORS,
    TAGLINE_MAX_LENGTH,
    KitResponse,
    ToneEnum,
)
from app.services import brand_kits, brands


_TONES = ", ".join(tone.value for tone in ToneEnum)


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

    @mcp.tool(
        description=(
            "Create a Brand you own. The name is trimmed, must be "
            f"{BRAND_NAME_MIN_LENGTH} to {BRAND_NAME_MAX_LENGTH} characters, and must "
            "differ from your other Brands' names (ignoring case)."
        )
    )
    async def create_brand(name: str) -> BrandResponse:
        return await call_service(lambda db, user: brands.create_brand(db, user, name))

    @mcp.tool()
    async def rename_brand(brand_id: UUID, name: str) -> BrandResponse:
        """Rename one of your Brands, under the same name rules as create_brand."""
        return await call_service(lambda db, user: brands.rename_brand(db, user, brand_id, name))

    @mcp.tool()
    async def get_brand_kit(brand_id: UUID) -> KitResponse:
        """Read one of your Brands' Brand Kit: its answers (tagline, tone, audience,
        colors, words to avoid), the summary derived from them, and its status
        (not_started, in_progress or complete)."""
        return await call_service(
            lambda db, user: brand_kits.get_brand_kit(db, brands.get_owned_brand(db, user, brand_id))
        )

    # The answers are plain values, not KitAnswers, so the service checks them
    # with the web's rules and its error names the field and the rule broken.
    @mcp.tool()
    async def update_brand_kit(
        brand_id: UUID,
        tagline: Annotated[
            str | None, Field(description=f"Up to {TAGLINE_MAX_LENGTH} characters.")
        ] = None,
        tone: Annotated[str | None, Field(description=f"One of: {_TONES}.")] = None,
        audience: Annotated[
            str | None,
            Field(description=f"{AUDIENCE_MIN_LENGTH} to {AUDIENCE_MAX_LENGTH} characters."),
        ] = None,
        colors: Annotated[
            list[str] | None,
            Field(description=f"Up to {MAX_COLORS} hex colors, such as #FF6600."),
        ] = None,
        avoid_words: Annotated[
            str | None,
            Field(description=f"Words to avoid, up to {AVOID_WORDS_MAX_LENGTH} characters."),
        ] = None,
    ) -> KitResponse:
        """Replace one of your Brands' Brand Kit answers, then return the Brand Kit
        with its refreshed summary and status.

        Every answer is replaced: one you leave out is cleared, so call
        get_brand_kit first to keep the answers you are not changing. The Brand
        Kit is complete once it has a tone, an audience and at least one color.
        """
        answers = {
            "tagline": tagline,
            "tone": tone,
            "audience": audience,
            "colors": colors or [],
            "avoid_words": avoid_words,
        }
        return await call_service(
            lambda db, user: brand_kits.update_brand_kit(
                db, brands.get_owned_brand(db, user, brand_id), answers
            )
        )
