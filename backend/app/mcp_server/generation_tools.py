"""Generation tools: the options, starting a Generation, following it, history, delete."""

import base64
import logging
from collections.abc import Awaitable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated
from uuid import UUID

import anyio
from mcp import types
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field

from app.mcp_server.auth import call_service
from app.models.generation import (
    DEFAULT_VIDEO_LENGTH_SECONDS,
    PROMPT_MAX_LENGTH,
    PROMPT_MIN_LENGTH,
    GenerationKindEnum,
    GenerationOptions,
    GenerationStatusEnum,
    ImagePresetEnum,
    LogoModeEnum,
    PlatformPreset,
    ProviderEnum,
    VideoLengthSeconds,
    VideoPresetEnum,
)
from app.services import brands, generations
from app.services.postprocess import shrink_to_fit
from app.services.presets import VIDEO_LENGTHS_SECONDS, video_cost_estimate_usd
from app.services.providers.gemini_omni import GeminiOmni

logger = logging.getLogger(__name__)

# The preview inlined with a succeeded Generation; the full image or video is only linked.
PREVIEW_LONG_SIDE = 512


@dataclass(frozen=True)
class GenerationRuntime:
    """How Generations run behind the tools.

    get_generation waits up to `wait_seconds` for a Generation in progress,
    re-reading it every `poll_interval_seconds`. The wait must stay below MCP
    client timeouts and the Next.js proxy timeout (frontend/next.config.mjs).
    """

    call_provider: generations.ProviderCall = generations.call_provider
    omni: GeminiOmni = field(default_factory=GeminiOmni)
    run_in_background: generations.BackgroundRunner = generations.run_in_background
    wait_seconds: float = 45.0
    poll_interval_seconds: float = 1.0


class GenerationOut(BaseModel):
    id: str
    brand_id: str
    kind: GenerationKindEnum
    status: GenerationStatusEnum
    prompt: str
    provider: ProviderEnum
    platform_preset: PlatformPreset
    width: int
    height: int
    logo_mode: LogoModeEnum
    length_seconds: int | None = Field(description="Null for images.")
    start_image_generation_id: str | None = Field(
        description="The image Generation the video begins from, if any; null for images."
    )
    image_url: str | None = Field(
        description="Public URL of the image once succeeded; null for videos."
    )
    video_url: str | None = Field(
        description="Public URL of the MP4 once succeeded; null for images."
    )
    cost_estimate_usd: float | None = Field(
        description="What the video should cost on the User's own Gemini bill; null for images."
    )
    warnings: list[str] = Field(
        description="What the User should know about it, such as a Start Image that gets cropped."
    )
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
        """List the values a Generation accepts: Providers, Platform Presets (each
        with its kind and its size in pixels), Logo Modes and video lengths (each
        with its Cost Estimate on the User's own Gemini bill).

        generate_image takes only Platform Presets of kind image, and generate_video
        only those of kind video. A Provider works only for a Brand with an active
        Provider Key for it. The watermark and both Logo Modes need a Brand with a Logo.
        """
        return generations.generation_options()

    @mcp.tool(
        description=(
            "Start a Generation for one of your Brands and return it at once as pending.\n\n"
            "The image is made in the background; follow it with get_generation. The "
            "Brand Kit is applied when it is complete. See list_generation_options for "
            "the values. The Brand needs an active Provider Key for the Provider, set "
            f"in the Basar web app. At most {generations.IN_PROGRESS_LIMIT} of your "
            "Generations can be in progress at once; wait for one to finish before "
            "starting another."
        )
    )
    async def generate_image(
        brand_id: UUID,
        prompt: Annotated[
            str,
            Field(
                description=(
                    f"What the image shows, {PROMPT_MIN_LENGTH} to {PROMPT_MAX_LENGTH} characters."
                )
            ),
        ],
        provider: ProviderEnum,
        platform_preset: ImagePresetEnum,
        logo_mode: LogoModeEnum = LogoModeEnum.none,
    ) -> GenerationOut:
        def start(db, user) -> Awaitable[dict]:
            brand = brands.get_owned_brand(db, user, brand_id)
            return generations.start_generation(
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

        return _generation_out(await call_service(start))

    @mcp.tool(
        description=(
            "Start a video Generation for one of your Brands and return it at once as "
            "pending.\n\n"
            f"Each video costs the User about {_video_cost_estimates()}, on their own Gemini "
            "bill. Make only the videos the User asked for.\n\n"
            "The video is made in the background; follow it with get_generation. The "
            "Brand Kit is applied when it is complete. See list_generation_options for "
            "the values. The Brand needs an active Gemini Provider Key on a paid plan, set "
            f"in the Basar web app. At most {generations.IN_PROGRESS_LIMIT} of your "
            "Generations, images and videos together, can be in progress at once; wait for "
            "one to finish before starting another."
        )
    )
    async def generate_video(
        brand_id: UUID,
        prompt: Annotated[
            str,
            Field(
                description=(
                    f"What happens in the video, {PROMPT_MIN_LENGTH} to {PROMPT_MAX_LENGTH} "
                    "characters."
                )
            ),
        ],
        platform_preset: VideoPresetEnum,
        length_seconds: VideoLengthSeconds = DEFAULT_VIDEO_LENGTH_SECONDS,
        logo_mode: LogoModeEnum = LogoModeEnum.none,
        start_image_generation_id: Annotated[
            UUID | None,
            Field(
                description=(
                    "A succeeded image Generation of the same Brand to use as the video's "
                    "first frame. One of another shape is cropped."
                )
            ),
        ] = None,
    ) -> GenerationOut:
        def start(db, user) -> Awaitable[dict]:
            brand = brands.get_owned_brand(db, user, brand_id)
            return generations.start_video_generation(
                db,
                brand,
                {
                    "prompt": prompt,
                    "platform_preset": platform_preset,
                    "length_seconds": length_seconds,
                    "logo_mode": logo_mode,
                    "start_image_generation_id": start_image_generation_id,
                },
                omni=runtime.omni,
                run_in_background=runtime.run_in_background,
            )

        return _generation_out(await call_service(start))

    @mcp.tool(
        description=(
            "Read one of your Generations: status, prompt, Provider, Platform Preset, "
            "Logo Mode, image or video URL, and the reason if it failed.\n\n"
            "While it is pending or processing, this waits up to about "
            f"{runtime.wait_seconds:.0f} seconds for it to finish and returns early when "
            "it does. If it is still running after that, call again. A succeeded "
            "Generation also comes with a small preview: the image, or the video's first "
            "frame."
        )
    )
    async def get_generation(generation_id: UUID) -> Annotated[types.CallToolResult, GenerationOut]:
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

    @mcp.tool(
        description=(
            "List one of your Brands' Generations, newest first, "
            f"{generations.HISTORY_PAGE_SIZE} per page, including ones still pending or "
            "processing.\n\n"
            "Filter by kind (image or video), by Provider and by status (pending, "
            "processing, succeeded or failed). Pass the returned next_cursor as cursor for "
            "the next page."
        )
    )
    async def list_generations(
        brand_id: UUID,
        kind: GenerationKindEnum | None = None,
        provider: ProviderEnum | None = None,
        status: GenerationStatusEnum | None = None,
        cursor: str | None = None,
    ) -> GenerationPageOut:
        def page(db, user) -> generations.GenerationPage:
            return generations.list_generations(
                db,
                brands.get_owned_brand(db, user, brand_id),
                kind=kind.value if kind else None,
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
        """Delete one of your Generations and its stored image or video.

        Deleting a video that is still being made also asks Google to stop it. This
        cannot be undone.
        """

        def delete(db, user) -> Awaitable[None]:
            brand = generations.owned_brand_of_generation(db, user, generation_id)
            return generations.delete_generation(
                db,
                brand,
                generation_id,
                omni=runtime.omni,
                run_in_background=runtime.run_in_background,
            )

        await call_service(delete)
        return DeletedGeneration(id=str(generation_id), deleted=True)


def _video_cost_estimates() -> str:
    """The Cost Estimate of each length: "$0.28 for 4 seconds, ... or $0.83 for 12 seconds"."""
    *shorter, longest = (
        f"${video_cost_estimate_usd(seconds):.2f} for {seconds} seconds"
        for seconds in VIDEO_LENGTHS_SECONDS
    )
    return f"{', '.join(shorter)} or {longest}"


def _generation_out(row: dict) -> GenerationOut:
    return GenerationOut.model_validate(generations.with_media_urls(row))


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
        return f"Generation {out.id} succeeded: {out.video_url or out.image_url}"
    if out.status is GenerationStatusEnum.failed:
        return f"Generation {out.id} failed. {out.error_code}: {out.error_message}"
    still = f"Generation {out.id} is still {out.status.value}."
    if out.kind is GenerationKindEnum.video:
        return (
            f"{still} Videos usually take under a minute, sometimes a few. "
            "Call get_generation again."
        )
    return f"{still} Call get_generation again to keep waiting."


async def _preview(row: dict) -> str | None:
    """A base64 PNG of the image, or of the video's first frame, PREVIEW_LONG_SIDE on its
    long side. None if the stored file can't be read; the URL is still in the result."""
    is_video = row["kind"] == GenerationKindEnum.video.value
    read = generations.read_first_frame if is_video else generations.read_image

    def shrink(db, _user) -> bytes | None:
        try:
            return shrink_to_fit(read(db, row), PREVIEW_LONG_SIDE)
        except Exception as exc:  # noqa: BLE001 - best effort, logged
            logger.warning(
                "generation preview unavailable generation_id=%s error=%s", row["id"], exc
            )
            return None

    png = await call_service(shrink)
    return base64.b64encode(png).decode() if png is not None else None
