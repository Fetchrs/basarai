"""Generation tools: the options, starting a Generation, following it, history, delete."""

import base64
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated
from uuid import UUID

import anyio
from mcp import types
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field

from app.mcp_server.tooling import call_async_service, call_service
from app.models.generation import (
    GenerationStatusEnum,
    LogoModeEnum,
    PlatformPresetEnum,
    ProviderEnum,
)
from app.services import brands, generations
from app.services.errors import DomainError, MissingProviderKeyError
from app.services.postprocess import shrink_to_fit
from app.services.presets import PLATFORM_PRESETS

logger = logging.getLogger(__name__)

# The preview inlined with a succeeded Generation; the full image is only linked.
PREVIEW_LONG_SIDE = 512


@dataclass(frozen=True)
class GenerationRuntime:
    """How Generations run behind the tools.

    get_generation waits up to `wait_seconds` for a Generation in progress,
    re-reading it every `poll_interval_seconds`. The wait must stay below MCP
    client timeouts and the Next.js proxy timeout (frontend/next.config.mjs).
    """

    call_provider: generations.ProviderCall = generations.call_provider
    run_in_background: generations.BackgroundRunner = generations.run_in_background
    wait_seconds: float = 45.0
    poll_interval_seconds: float = 1.0


class Option(BaseModel):
    id: str
    label: str


class PlatformPresetOption(Option):
    width: int
    height: int


class GenerationOptions(BaseModel):
    providers: list[Option]
    platform_presets: list[PlatformPresetOption]
    logo_modes: list[Option]


_PROVIDER_LABELS = {ProviderEnum.openai: "OpenAI", ProviderEnum.gemini: "Gemini"}
_LOGO_MODE_LABELS = {
    LogoModeEnum.none: "Leave the Logo out",
    LogoModeEnum.prompt: "Describe the Logo in the prompt",
    LogoModeEnum.watermark: "Stamp the Logo on as a watermark",
    LogoModeEnum.both: "Describe the Logo in the prompt and stamp it on",
}


class GenerationOut(BaseModel):
    id: str
    brand_id: str
    status: GenerationStatusEnum
    prompt: str
    provider: ProviderEnum
    platform_preset: PlatformPresetEnum
    width: int
    height: int
    logo_mode: LogoModeEnum
    image_url: str | None = Field(description="Public URL of the image once succeeded.")
    error_code: str | None = Field(description="Why a failed Generation failed.")
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None


class GenerationPageOut(BaseModel):
    generations: list[GenerationOut]
    next_cursor: str | None = Field(
        description="Pass as cursor to get the next page; null on the last page."
    )


class DeletedGeneration(BaseModel):
    id: str
    deleted: bool


def register(mcp: FastMCP, runtime: GenerationRuntime) -> None:
    @mcp.tool()
    async def list_generation_options() -> GenerationOptions:
        """List the values generate_image accepts: Providers, Platform Presets (each
        with its size in pixels) and Logo Modes.

        A Provider works only for a Brand with an active Provider Key for it.
        The watermark and both Logo Modes need a Brand with a Logo.
        """
        return GenerationOptions(
            providers=[Option(id=p.value, label=_PROVIDER_LABELS[p]) for p in ProviderEnum],
            platform_presets=[
                PlatformPresetOption(id=preset_id, label=label, width=width, height=height)
                for preset_id, (width, height, label) in PLATFORM_PRESETS.items()
            ],
            logo_modes=[Option(id=m.value, label=_LOGO_MODE_LABELS[m]) for m in LogoModeEnum],
        )

    @mcp.tool()
    async def generate_image(
        brand_id: UUID,
        prompt: Annotated[str, Field(description="What the image shows, 3 to 4000 characters.")],
        provider: ProviderEnum,
        platform_preset: PlatformPresetEnum,
        logo_mode: LogoModeEnum = LogoModeEnum.none,
    ) -> GenerationOut:
        """Start a Generation for one of your Brands and return it at once as pending.

        The image is made in the background; follow it with get_generation. The
        Brand Kit is applied when it is complete. See list_generation_options for
        the values. The Brand needs an active Provider Key for the Provider, set
        in the Basar web app. At most 3 of your Generations can be in progress at
        once; wait for one to finish before starting another.
        """

        brand = await call_service(lambda db, user: brands.get_owned_brand(db, user, brand_id))

        async def start(db, _user) -> dict:
            try:
                return await generations.start_generation(
                    db,
                    brand,
                    {
                        "prompt": prompt,
                        "provider": provider,
                        "platform_preset": platform_preset,
                        "logo_mode": logo_mode,
                    },
                    call_provider=runtime.call_provider,
                    run_in_background=runtime.run_in_background,
                )
            except MissingProviderKeyError as exc:
                raise DomainError(
                    exc.code,
                    f"This Brand has no active {provider.value} Provider Key. Provider Keys "
                    "are managed only in the Basar web app: ask the User to add or "
                    "activate one on the Brand's Keys page there, then try again.",
                ) from exc

        return _generation_out(await call_async_service(start))

    @mcp.tool()
    async def get_generation(generation_id: UUID) -> Annotated[types.CallToolResult, GenerationOut]:
        """Read one of your Generations: status, prompt, Provider, Platform Preset,
        Logo Mode, image URL, and the reason if it failed.

        While it is pending or processing, this waits up to about 45 seconds for
        it to finish and returns early when it does. If it is still running
        after that, call again. A succeeded Generation also comes with a small
        preview of the image.
        """
        brand = await call_service(
            lambda db, user: generations.owned_brand_of_generation(db, user, generation_id)
        )

        def read(db, _user) -> dict:
            return generations.get_generation(db, brand, generation_id)

        row = await call_service(read)
        deadline = anyio.current_time() + runtime.wait_seconds
        while row["status"] in generations.IN_PROGRESS_STATUSES:
            remaining = deadline - anyio.current_time()
            if remaining <= 0:
                break
            await anyio.sleep(min(runtime.poll_interval_seconds, remaining))
            row = await call_service(read)
        return await _generation_result(row)

    @mcp.tool()
    async def list_generations(
        brand_id: UUID,
        provider: ProviderEnum | None = None,
        status: GenerationStatusEnum | None = None,
        cursor: str | None = None,
    ) -> GenerationPageOut:
        """List one of your Brands' Generations, newest first, 24 per page,
        including ones still pending or processing.

        Filter by Provider and by status (pending, processing, succeeded or
        failed). Pass the returned next_cursor as cursor for the next page.
        """

        def page(db, user) -> generations.GenerationPage:
            return generations.list_generations(
                db,
                brands.get_owned_brand(db, user, brand_id),
                provider=provider.value if provider else None,
                status=status.value if status else None,
                cursor=cursor,
            )

        result = await call_service(page)
        return GenerationPageOut(
            generations=[_generation_out(row) for row in result.rows],
            next_cursor=result.next_cursor,
        )

    @mcp.tool()
    async def delete_generation(generation_id: UUID) -> DeletedGeneration:
        """Delete one of your Generations and its stored image. This cannot be undone."""

        def delete(db, user) -> None:
            brand = generations.owned_brand_of_generation(db, user, generation_id)
            generations.delete_generation(db, brand, generation_id)

        await call_service(delete)
        return DeletedGeneration(id=str(generation_id), deleted=True)


def _generation_out(row: dict) -> GenerationOut:
    return GenerationOut(
        id=row["id"],
        brand_id=row["brand_id"],
        status=row["status"],
        prompt=row["prompt"],
        provider=row["provider"],
        platform_preset=row["platform_preset"],
        width=row["width"],
        height=row["height"],
        logo_mode=row["logo_mode"],
        image_url=generations.image_url(row.get("image_path")),
        error_code=row.get("error_code"),
        error_message=row.get("error_message"),
        created_at=row["created_at"],
        completed_at=row.get("completed_at"),
    )


async def _generation_result(row: dict) -> types.CallToolResult:
    """The Generation as structured data, plus a preview image once it succeeded."""
    out = _generation_out(row)
    content: list[types.TextContent | types.ImageContent] = [
        types.TextContent(type="text", text=f"{_status_line(out)}\n{out.model_dump_json()}")
    ]
    if out.status is GenerationStatusEnum.succeeded:
        preview = await _preview(row)
        if preview is not None:
            content.append(types.ImageContent(type="image", data=preview, mimeType="image/png"))
    return types.CallToolResult(content=content, structuredContent=out.model_dump(mode="json"))


def _status_line(out: GenerationOut) -> str:
    if out.status is GenerationStatusEnum.succeeded:
        return f"Generation {out.id} succeeded: {out.image_url}"
    if out.status is GenerationStatusEnum.failed:
        return f"Generation {out.id} failed. {out.error_code}: {out.error_message}"
    return (
        f"Generation {out.id} is still {out.status.value}. "
        "Call get_generation again to keep waiting."
    )


async def _preview(row: dict) -> str | None:
    """A base64 PNG of the image, PREVIEW_LONG_SIDE on its long side, or None if
    the stored image can't be read; the URL still points to it."""
    try:
        png = await call_service(
            lambda db, _user: shrink_to_fit(generations.read_image(db, row), PREVIEW_LONG_SIDE)
        )
    except ToolError:
        logger.warning("generation preview unavailable generation_id=%s", row["id"])
        return None
    return base64.b64encode(png).decode()
