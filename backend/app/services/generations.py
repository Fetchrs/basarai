"""Generations: start one, read and page through history, delete one.

Starting a Generation stores it as `pending` and returns; a background task makes
the image or video and moves the row through `processing` to `succeeded` or `failed`.
That task dies with the process, so a scan on a timer goes on with the videos Google
still has, and fails the Generations that nothing can finish.

Each function takes the OwnedBrand from `brands.get_owned_brand`; a Generation
that belongs to another Brand reads as GenerationNotFoundError. Rows are returned as
stored; adapters shape them for their callers.
"""

import asyncio
import base64
import json
import logging
from binascii import Error as BinasciiError
from collections.abc import AsyncIterator, Awaitable, Callable, Coroutine, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager, contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from itertools import batched, count
from math import gcd
from mimetypes import guess_type
from typing import Any
from uuid import UUID, uuid4

from storage3.exceptions import StorageException
from supabase import Client

from app.config import settings
from app.core.auth import User
from app.core.supabase import public_url
from app.core.vault import read_secret
from app.models.generation import (
    Choice,
    GenerateRequest,
    GenerateVideoRequest,
    GenerationKindEnum,
    GenerationOptions,
    GenerationStatusEnum,
    LogoModeEnum,
    PlatformPresetChoice,
    ProviderEnum,
    VideoLengthChoice,
)
from app.services import brand_kits, brands
from app.services.brands import OwnedBrand
from app.services.error_mapping import (
    VIDEO_CREATE_TIMEOUT_MESSAGE,
    VIDEO_ERROR_MESSAGES,
    VIDEO_KEY_UNREADABLE_MESSAGE,
    VIDEO_LOGO_DELETED_MESSAGE,
    classify_provider_error,
)
from app.services.errors import (
    BrandNotFoundError,
    GenerationLimitReachedError,
    GenerationNotFoundError,
    InvalidInputError,
    LogoRequiredError,
    MissingProviderKeyError,
    NoVideoAccessError,
    StorageFailedError,
    parse_input,
)
from app.services.postprocess import first_frame_jpeg, resize_to_preset, stamp_logo
from app.services.presets import (
    MODEL_FOR_PROVIDER,
    PLATFORM_PRESETS,
    PRESET_TO_ASPECT_RATIO,
    PROVIDER_LABELS,
    VIDEO_LENGTHS_SECONDS,
    VIDEO_MODEL,
    PresetSpec,
    video_cost_estimate_usd,
)
from app.services.prompt_composer import (
    build_platform_context,
    compose_full_prompt,
    compose_video_prompt,
)
from app.services.providers.base import ProviderError, ProviderResult
from app.services.providers.gemini_image import gemini_generate
from app.services.providers.gemini_omni import (
    CREATE_TIMEOUT_SECONDS,
    GeminiOmni,
    InlineImage,
    InputRefusedError,
)
from app.services.providers.openai_image import openai_generate
from app.services.providers.openrouter_image import openrouter_generate
from app.services.watermark import apply_watermark

logger = logging.getLogger(__name__)

HISTORY_PAGE_SIZE = 24
_PENDING = GenerationStatusEnum.pending.value
_PROCESSING = GenerationStatusEnum.processing.value
_SUCCEEDED = GenerationStatusEnum.succeeded.value
_FAILED = GenerationStatusEnum.failed.value
IN_PROGRESS_STATUSES = (_PENDING, _PROCESSING)
PROVIDER_TIMEOUT_SECONDS = 120.0
# How long Google has to make a video, from when it was sent.
VIDEO_TIMEOUT_SECONDS = 600.0
# How often Basar tries to copy a finished video into Storage. The wait between tries
# starts at COPY_BACKOFF_SECONDS and doubles.
COPY_TRIES = 3
COPY_BACKOFF_SECONDS = 5.0
# How often a running Basar looks for videos to go on with and for stuck Generations.
SCAN_SECONDS = 30.0
# Background work dies with the process. A Generation still in progress after this long
# has no work left behind it, so it reads as failed. For a video this is only the time
# until Google accepts it: from then on a scan can pick it up again.
STUCK_AFTER = {
    GenerationKindEnum.image.value: timedelta(seconds=PROVIDER_TIMEOUT_SECONDS + 120),
    GenerationKindEnum.video.value: timedelta(seconds=CREATE_TIMEOUT_SECONDS + 60),
}
VIDEO_POLL_SECONDS = 5.0
# A poll that fails this way says nothing about the video, which Google is still making.
_POLL_AGAIN_CODES = {"NETWORK", "TIMEOUT", "RATE_LIMITED", "PROVIDER_SERVER_ERROR"}
STUCK_ERROR_CODE = "INTERRUPTED"
STUCK_ERROR_MESSAGES = {
    GenerationKindEnum.image.value: (
        "This Generation stopped before it finished. Please try again."
    ),
    GenerationKindEnum.video.value: VIDEO_ERROR_MESSAGES[STUCK_ERROR_CODE],
}
# What Supabase Storage takes in one request.
_MOST_FILES_REMOVED_AT_ONCE = 1000
_MOST_FILES_LISTED_AT_ONCE = 1000
# How many Generations one User may have in progress at once, across all their Brands.
IN_PROGRESS_LIMIT = 3

_LOGO_MODE_LABELS = {
    LogoModeEnum.none: "Leave the Logo out",
    LogoModeEnum.prompt: "Describe the Logo in the prompt",
    LogoModeEnum.watermark: "Stamp the Logo on as a watermark",
    LogoModeEnum.both: "Describe the Logo in the prompt and stamp it on",
}
_HISTORY_FILTER_VALUES = {
    "provider": {p.value for p in ProviderEnum},
    "status": {s.value for s in GenerationStatusEnum},
    "platform_preset": set(PLATFORM_PRESETS),
    "kind": {k.value for k in GenerationKindEnum},
}
_LOGO_STAMP_MODES = (LogoModeEnum.watermark, LogoModeEnum.both)
_LOGO_PROMPT_MODES = (LogoModeEnum.prompt, LogoModeEnum.both)
_NO_LOGO_TO_STAMP_WARNING = (
    "Basar didn't stamp the Logo on this video. The Logo was deleted before the video was finished."
)


@dataclass(frozen=True)
class GenerationPage:
    rows: list[dict]
    next_cursor: str | None


ProviderCall = Callable[..., Awaitable[ProviderResult]]
BackgroundRunner = Callable[[Coroutine[Any, Any, None]], None]


class Clock:
    """The time a video's limits go by. Tests pass one they can move."""

    def now(self) -> datetime:
        return datetime.now(UTC)

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)

    def timeout(self, seconds: float) -> AbstractAsyncContextManager:
        """Raises TimeoutError when the block takes longer than `seconds`."""
        return asyncio.timeout(seconds)


@dataclass(frozen=True)
class VideoRun:
    """What the work on one video needs, from sending it to Google to storing its clip."""

    client: Client
    brand: OwnedBrand
    row: dict
    active_key: dict
    api_key: str = field(repr=False)
    # Read once, so a User who changes the Logo meanwhile doesn't lose the clip. None when
    # the Logo Mode uses no Logo or the Brand has none.
    logo: InlineImage | None = field(repr=False)
    omni: GeminiOmni
    clock: Clock
    # Names this run's files, so another poller on the same video can't overwrite them.
    id: str = field(default_factory=lambda: uuid4().hex)


_omni = GeminiOmni()
_clock = Clock()

# Strong references, so running Generations are not garbage-collected mid-flight.
_background_tasks: set[asyncio.Task] = set()
# The ids of the videos this process is working on, so a scan leaves them alone.
_videos_in_hand: set[str] = set()


def generation_options() -> GenerationOptions:
    """The values a Generation accepts, the same for every Brand."""
    return GenerationOptions(
        providers=[Choice(id=p.value, label=PROVIDER_LABELS[p.value]) for p in ProviderEnum],
        platform_presets=[
            PlatformPresetChoice(id=preset_id, **preset._asdict())
            for preset_id, preset in PLATFORM_PRESETS.items()
        ],
        logo_modes=[Choice(id=m.value, label=_LOGO_MODE_LABELS[m]) for m in LogoModeEnum],
        video_lengths=[
            VideoLengthChoice(
                seconds=seconds, cost_estimate_usd=video_cost_estimate_usd(seconds)
            )
            for seconds in VIDEO_LENGTHS_SECONDS
        ],
    )


async def call_provider(
    provider: ProviderEnum,
    *,
    api_key: str,
    prompt: str,
    width: int,
    height: int,
    aspect_ratio: str,
    model: str,
) -> ProviderResult:
    """Ask the Provider for one image; every failure surfaces as ProviderError."""
    try:
        if provider is ProviderEnum.openai:
            return await asyncio.wait_for(
                openai_generate(
                    api_key=api_key, prompt=prompt, width=width, height=height, model=model
                ),
                timeout=PROVIDER_TIMEOUT_SECONDS,
            )
        if provider is ProviderEnum.openrouter:
            return await asyncio.wait_for(
                openrouter_generate(
                    api_key=api_key, prompt=prompt, aspect_ratio=aspect_ratio, model=model
                ),
                timeout=PROVIDER_TIMEOUT_SECONDS,
            )
        return await asyncio.wait_for(
            asyncio.to_thread(
                gemini_generate,
                api_key=api_key,
                prompt=prompt,
                aspect_ratio=aspect_ratio,
                model=model,
            ),
            timeout=PROVIDER_TIMEOUT_SECONDS,
        )
    except TimeoutError as exc:
        raise ProviderError(
            "TIMEOUT", "The request took too long to complete. Please try again."
        ) from exc
    except ProviderError:
        raise
    except Exception as exc:
        code, user_msg = classify_provider_error(exc)
        raise ProviderError(code, user_msg) from exc


def run_in_background(work: Coroutine[Any, Any, None]) -> None:
    """Run `work` as a task on the current event loop; it dies with the process."""
    task = asyncio.get_running_loop().create_task(work)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


async def start_generation(
    client: Client,
    brand: OwnedBrand,
    request: GenerateRequest | dict,
    *,
    call_provider: ProviderCall = call_provider,
    run_in_background: BackgroundRunner = run_in_background,
) -> dict:
    """Store a pending Generation for `brand`, hand the work to the background, return the row.

    Input, Logo, Provider Key and in-progress limit problems raise before anything is
    stored. Everything after that (the Provider call, resize, watermark, upload) ends
    up on the row as `succeeded` or `failed`; read it back with `get_generation`.
    Database calls run in a worker thread: the limit check can wait on a lock.
    """
    body = parse_input(GenerateRequest, request)
    if body.logo_mode in _LOGO_STAMP_MODES and not brand.logo_path:
        raise LogoRequiredError()
    active_key = await asyncio.to_thread(_active_key, client, brand.id, body.provider.value)

    row = await asyncio.to_thread(
        _insert_pending,
        client,
        brand.id,
        prompt=body.prompt,
        provider=body.provider,
        model=MODEL_FOR_PROVIDER[body.provider.value],
        preset_id=body.platform_preset.value,
        logo_mode=body.logo_mode,
        now=_clock.now(),
    )
    logger.info(
        "generate start generation_id=%s brand_id=%s provider=%s preset=%s logo_mode=%s",
        row["id"], brand.id, body.provider.value,
        body.platform_preset.value, body.logo_mode.value,
    )
    run_in_background(_make_image(client, brand, row, active_key, call_provider))
    return row


async def start_video_generation(
    client: Client,
    brand: OwnedBrand,
    request: GenerateVideoRequest | dict,
    *,
    omni: GeminiOmni = _omni,
    clock: Clock = _clock,
    run_in_background: BackgroundRunner = run_in_background,
) -> dict:
    """Store a pending video Generation, hand the work to the background, return the row.

    The video counterpart of `start_generation`: the same problems raise before
    anything is stored, and everything after that ends up on the row.
    """
    body = parse_input(GenerateVideoRequest, request)
    start_image = None
    if body.start_image_generation_id is not None:
        start_image = await asyncio.to_thread(
            _find_start_image, client, brand, body.start_image_generation_id
        )
    if body.logo_mode in _LOGO_STAMP_MODES and not brand.logo_path:
        raise LogoRequiredError()
    provider = ProviderEnum.gemini
    active_key = await asyncio.to_thread(_active_key, client, brand.id, provider.value)
    if active_key["no_video_access_at"]:
        raise NoVideoAccessError()

    row = await asyncio.to_thread(
        _insert_pending,
        client,
        brand.id,
        prompt=body.prompt,
        provider=provider,
        model=VIDEO_MODEL,
        preset_id=body.platform_preset.value,
        logo_mode=body.logo_mode,
        now=clock.now(),
        length_seconds=body.length_seconds,
        start_image=start_image,
    )
    logger.info(
        "generate video start generation_id=%s brand_id=%s preset=%s length_seconds=%d logo_mode=%s",
        row["id"], brand.id, body.platform_preset.value, body.length_seconds, body.logo_mode.value,
    )
    run_in_background(_make_video(client, brand, row, active_key, omni, clock))
    return row


async def keep_scanning_generations(
    client: Client, *, omni: GeminiOmni = _omni, clock: Clock = _clock
) -> None:
    """Scan now and then every SCAN_SECONDS, for as long as the app runs.

    One scan at startup would miss a video: during a deploy, the old container can save
    an interaction id after the new one has looked, and then stop.
    """
    while True:
        try:
            await scan_generations(client, omni=omni, clock=clock)
        except Exception:
            logger.exception("could not scan the Generations in progress, trying again")
        await clock.sleep(SCAN_SECONDS)


async def scan_generations(
    client: Client,
    *,
    omni: GeminiOmni = _omni,
    clock: Clock = _clock,
    run_in_background: BackgroundRunner = run_in_background,
) -> None:
    """Go on with the videos Google accepted, and fail the stuck Generations, of every Brand.

    Videos this process is already working on are left alone.
    """
    in_hand = set(_videos_in_hand)
    rows = await asyncio.to_thread(_in_progress, client)
    # Those that finished while the database answered are still in `rows`, as they were.
    in_hand |= _videos_in_hand
    for row in rows:
        if _is_at_google(row) and row["id"] not in in_hand:
            logger.info(
                "video resumed generation_id=%s brand_id=%s", row["id"], row["brand_id"]
            )
            run_in_background(_resume_video(client, row, omni, clock))
    await asyncio.to_thread(_fail_stuck, client, rows, clock.now())


def _insert_pending(
    client: Client,
    brand_id: str,
    *,
    prompt: str,
    provider: ProviderEnum,
    model: str,
    preset_id: str,
    logo_mode: LogoModeEnum,
    now: datetime,
    length_seconds: int | None = None,
    start_image: dict | None = None,
) -> dict:
    """Store a pending Generation unless the Brand's owner is at IN_PROGRESS_LIMIT.

    The Platform Preset decides whether it is an image or a video; a video needs
    its `length_seconds`, which sets its Cost Estimate. `start_image` is the image
    Generation a video begins from.

    The database function counts and inserts under a per-owner lock, so parallel
    starts cannot slip past the limit. An image past its STUCK_AFTER doesn't count, nor
    does a video VIDEO_TIMEOUT_SECONDS after it was sent.
    """
    preset = PLATFORM_PRESETS[preset_id]
    stuck_before = now - STUCK_AFTER[GenerationKindEnum.image.value]
    video_expired_before = now - timedelta(seconds=VIDEO_TIMEOUT_SECONDS)
    rows = (
        client.rpc(
            "insert_pending_generation",
            {
                "p_id": str(uuid4()),
                "p_brand_id": brand_id,
                "p_kind": preset.kind.value,
                "p_prompt": prompt,
                "p_provider": provider.value,
                "p_model": model,
                "p_platform_preset": preset_id,
                "p_width": preset.width,
                "p_height": preset.height,
                "p_logo_mode": logo_mode.value,
                "p_length_seconds": length_seconds,
                "p_cost_estimate_usd": (
                    None if length_seconds is None else video_cost_estimate_usd(length_seconds)
                ),
                "p_limit": IN_PROGRESS_LIMIT,
                "p_stuck_before": stuck_before.isoformat(),
                "p_video_expired_before": video_expired_before.isoformat(),
                "p_start_image_generation_id": start_image and start_image["id"],
                "p_warnings": _crop_warnings(start_image, preset) if start_image else [],
            },
        )
        .execute()
        .data
    )
    if not rows:
        raise GenerationLimitReachedError(IN_PROGRESS_LIMIT)
    return rows[0]


def _find_start_image(client: Client, brand: OwnedBrand, generation_id: UUID) -> dict:
    """The Brand's succeeded image Generation with this id; anything else is refused."""
    try:
        row = _find_generation(client, brand, generation_id)
    except GenerationNotFoundError:
        row = None
    if (
        row is None
        or row["kind"] != GenerationKindEnum.image.value
        or row["status"] != _SUCCEEDED
    ):
        raise InvalidInputError(
            "This Start Image can't be used. It must be one of this Brand's finished images. "
            "Choose another one."
        )
    return row


def _crop_warnings(start_image: dict, preset: PresetSpec) -> list[str]:
    """What Google will do to a Start Image that isn't in the video's shape."""
    width, height = start_image["width"], start_image["height"]
    if width * preset.height == height * preset.width:
        return []
    from_shape, to_shape = _shape(width, height), _shape(preset.width, preset.height)
    return [f"The Start Image is {from_shape}, so Google will center-crop it to {to_shape}."]


def _shape(width: int, height: int) -> str:
    """The aspect ratio as people write it: 9:16, or 1.9:1 when the exact one is unwieldy."""
    divisor = gcd(width, height)
    if max(width, height) // divisor <= 16:
        return f"{width // divisor}:{height // divisor}"
    return f"{width / height:.1f}:1"


async def _make_image(
    client: Client, brand: OwnedBrand, row: dict, active_key: dict, call_provider: ProviderCall
) -> None:
    """Drive a pending Generation to `succeeded` or `failed`. Never raises.

    Everything but the Provider call is blocking (database, Vault, storage, image
    processing), so it runs in a worker thread and the event loop stays free.
    """
    async with _failures_marked(client, row, _clock):
        request = await asyncio.to_thread(_claim, client, brand, row, active_key)
        if request is None:
            logger.warning("generate skipped, no longer pending generation_id=%s", row["id"])
            return
        result = await call_provider(ProviderEnum(row["provider"]), **request)
        await asyncio.to_thread(_store_image, client, brand, row, active_key, result)


async def _make_video(
    client: Client,
    brand: OwnedBrand,
    row: dict,
    active_key: dict,
    omni: GeminiOmni,
    clock: Clock,
) -> None:
    """Drive a pending video Generation to `succeeded` or `failed`. Never raises."""
    async with _in_hand(row), _failures_marked(client, row, clock, key_id=active_key["id"]):
        claimed = await asyncio.to_thread(_claim_video, client, row, active_key, clock.now())
        if claimed is None:
            logger.warning("generate skipped, no longer pending generation_id=%s", row["id"])
            return
        api_key, row = claimed
        logo = await asyncio.to_thread(_logo_of, client, brand, row)
        if logo is None and _stamps_logo(row):
            raise ProviderError(LogoRequiredError().code, VIDEO_LOGO_DELETED_MESSAGE)
        run = VideoRun(client, brand, row, active_key, api_key, logo, omni, clock)
        interaction_id = await _create_interaction(run)
        try:
            accepted = await _save_interaction_id(run, interaction_id)
        except Exception:
            await _cancel(omni, api_key, interaction_id)
            raise
        if not accepted:
            logger.warning("video deleted before Google accepted it generation_id=%s", row["id"])
            await _cancel(omni, api_key, interaction_id)
            return
        with _left_for_the_next_scan(row):
            await _collect_video(replace(run, row=accepted[0]))


async def _resume_video(client: Client, row: dict, omni: GeminiOmni, clock: Clock) -> None:
    """Drive a video that Google accepted to `succeeded` or `failed`. Never raises."""
    async with _in_hand(row), _failures_marked(client, row, clock):
        with _left_for_the_next_scan(row):
            try:
                active_key, api_key = await asyncio.to_thread(_key_for, client, row)
            except MissingProviderKeyError as exc:
                raise ProviderError(exc.code, VIDEO_ERROR_MESSAGES[exc.code]) from exc
            brand = await asyncio.to_thread(_brand_of, client, row)
            logo = await asyncio.to_thread(_logo_of, client, brand, row)
            await _collect_video(
                VideoRun(client, brand, row, active_key, api_key, logo, omni, clock)
            )


async def _create_interaction(run: VideoRun) -> str:
    """Send the video to Google; returns the interaction id once Google accepts it."""
    row = run.row
    start_image = await asyncio.to_thread(_start_image_of, run)
    prompt, prompt_without_logo_image = await asyncio.to_thread(_video_prompts, run)
    try:
        async with run.clock.timeout(CREATE_TIMEOUT_SECONDS):
            return await _create_without_a_refused_logo(
                run.omni,
                logo=run.logo if _shows_logo(run) else None,
                prompt=prompt,
                prompt_without_logo_image=prompt_without_logo_image,
                start_image=start_image,
                api_key=run.api_key,
                model=row["model"],
                aspect_ratio=PRESET_TO_ASPECT_RATIO[row["platform_preset"]],
                length_seconds=row["length_seconds"],
            )
    except TimeoutError as exc:
        raise ProviderError("TIMEOUT", VIDEO_CREATE_TIMEOUT_MESSAGE) from exc
    except ProviderError as exc:
        if exc.code != "TIMEOUT":
            raise
        raise ProviderError("TIMEOUT", VIDEO_CREATE_TIMEOUT_MESSAGE) from exc


async def _create_without_a_refused_logo(
    omni: GeminiOmni,
    *,
    logo: InlineImage | None,
    prompt: str,
    prompt_without_logo_image: str,
    **request,
) -> str:
    """Start the video; if Google refuses it with the Logo's image, try once without.

    Google doesn't say whether it refused the prompt or the image. A bad prompt is
    refused again, and that second reason is the one the User sees.
    """
    try:
        return await omni.create(logo=logo, prompt=prompt, **request)
    except InputRefusedError as exc:
        if logo is None:
            raise
        logger.warning("video refused with the Logo, trying without it code=%s", exc.code)
        return await omni.create(logo=None, prompt=prompt_without_logo_image, **request)


async def _save_interaction_id(run: VideoRun, interaction_id: str) -> list[dict]:
    """Store Google's id for the video; returns the changed row, or none if it is gone.

    The id is the only way to a clip the User pays for, so this tries for as long as
    Google may take to make it.
    """
    while True:
        try:
            return await asyncio.to_thread(
                _update_processing,
                run.client,
                run.row["id"],
                {"provider_request_id": interaction_id},
            )
        except Exception:
            if run.clock.now() >= _deadline(run.row):
                raise
            logger.warning(
                "could not save the interaction id, trying again generation_id=%s",
                run.row["id"], exc_info=True,
            )
        await run.clock.sleep(VIDEO_POLL_SECONDS)


def _deadline(row: dict) -> datetime:
    """When Google's time to make a video that was sent runs out."""
    return datetime.fromisoformat(row["sent_at"]) + timedelta(seconds=VIDEO_TIMEOUT_SECONDS)


async def _collect_video(run: VideoRun) -> None:
    """Wait for Google to make the video, then copy it into Storage.

    Two processes may do this for one video, such as the old and the new container
    during a deploy. Only the first to change its status does; the other one's changes
    find the Generation no longer processing.
    """
    if await _completed_in_time(run):
        await _copy_video(run)


async def _completed_in_time(run: VideoRun) -> bool:
    """Poll the interaction until its video is ready; raises ProviderError if it failed.

    False when Google ran out of time: the Generation is then failed, and Google is
    asked to stop.
    """
    row, clock = run.row, run.clock
    interaction_id = row["provider_request_id"]
    while True:
        try:
            interaction = await run.omni.get(api_key=run.api_key, interaction_id=interaction_id)
        except Exception as exc:
            if isinstance(exc, ProviderError) and exc.code not in _POLL_AGAIN_CODES:
                raise
            logger.warning(
                "video poll failed, trying again interaction_id=%s", interaction_id, exc_info=True
            )
        else:
            if interaction.error is not None:
                raise interaction.error
            if interaction.status == "completed":
                return True
        if clock.now() >= _deadline(row):
            break
        await clock.sleep(VIDEO_POLL_SECONDS)

    # Failed first, then cancelled: another poller that sees the cancelled interaction
    # would otherwise store its own reason for it.
    await asyncio.to_thread(
        _mark_failed,
        run.client,
        row["id"],
        "TIMEOUT",
        VIDEO_ERROR_MESSAGES["TIMEOUT"],
        clock.now(),
    )
    logger.warning("video timed out generation_id=%s", row["id"])
    await _cancel(run.omni, run.api_key, interaction_id)
    return False


async def _copy_video(run: VideoRun) -> None:
    """Bring the finished clip into Storage; the Generation fails after COPY_TRIES tries.

    Google keeps the clip for days, so each try reads it from there again.
    """
    row = run.row
    for failed_tries in range(COPY_TRIES):
        if failed_tries:
            await run.clock.sleep(COPY_BACKOFF_SECONDS * 2 ** (failed_tries - 1))
        try:
            video = await run.omni.download(
                api_key=run.api_key, interaction_id=row["provider_request_id"]
            )
            await asyncio.to_thread(_store_video, run, video)
            return
        except Exception as exc:
            if isinstance(exc, ProviderError) and exc.code == "EMPTY_RESPONSE":
                # Google made no clip, so there is nothing to copy.
                raise
            logger.warning("copying video failed generation_id=%s", row["id"], exc_info=True)

    await asyncio.to_thread(
        _mark_failed,
        run.client,
        row["id"],
        "STORAGE_FAILED",
        VIDEO_ERROR_MESSAGES["STORAGE_FAILED"],
        run.clock.now(),
    )
    await asyncio.to_thread(_remove_unused_files, run.client, row)


async def _cancel(omni: GeminiOmni, api_key: str, interaction_id: str) -> None:
    """Ask Google to stop making a video, best effort."""
    try:
        await omni.cancel(api_key=api_key, interaction_id=interaction_id)
    except Exception:
        logger.warning("could not cancel video interaction_id=%s", interaction_id, exc_info=True)


@asynccontextmanager
async def _in_hand(row: dict) -> AsyncIterator[None]:
    """Keep this process's scans off a video while it is being worked on."""
    _videos_in_hand.add(row["id"])
    try:
        yield
    finally:
        _videos_in_hand.discard(row["id"])


@contextmanager
def _left_for_the_next_scan(row: dict) -> Iterator[None]:
    """Keep a video that Google has `processing` when something in Basar goes wrong.

    Only a ProviderError says the video itself can't be had. Anything else, such as a
    database that is away, may pass, and the User pays for the clip either way.
    """
    try:
        yield
    except ProviderError:
        raise
    except Exception:
        logger.exception("could not go on with a video for now generation_id=%s", row["id"])


@asynccontextmanager
async def _failures_marked(
    client: Client, row: dict, clock: Clock, *, key_id: str | None = None
) -> AsyncIterator[None]:
    """Turn anything raised while making a Generation into a `failed` row. Never raises.

    When the failure can't be stored either, a scan fails the Generation later. `key_id`
    is the Provider Key it was sent with, when that is known.
    """
    generation_id = row["id"]
    brand_id = row["brand_id"]
    try:
        try:
            yield
        except ProviderError as e:
            # First, so whoever sees the failure also sees the flag.
            if e.code == "VIDEO_NOT_AVAILABLE":
                await asyncio.to_thread(_flag_key_without_video, client, row, key_id)
            await asyncio.to_thread(
                _mark_failed, client, generation_id, e.code, e.user_message, clock.now()
            )
            logger.info(
                "generate failed code=%s generation_id=%s brand_id=%s",
                e.code, generation_id, brand_id,
            )
        except Exception:
            logger.exception(
                "generate pipeline unexpected error generation_id=%s brand_id=%s",
                generation_id, brand_id,
            )
            await asyncio.to_thread(
                _mark_failed, client, generation_id, "INTERNAL_ERROR", "Internal error", clock.now()
            )
    except Exception:
        logger.exception("could not mark generation failed generation_id=%s", generation_id)


def _claim_video(
    client: Client, row: dict, active_key: dict, now: datetime
) -> tuple[str, dict] | None:
    """Move the video to `processing`, about to be sent; returns the Gemini API key and the row.

    Returns None when the Generation is no longer pending, so it has no work left.
    """
    api_key = read_secret(active_key["vault_secret_id"], client)
    if not api_key:
        raise ProviderError("NO_ACTIVE_KEY", VIDEO_KEY_UNREADABLE_MESSAGE)
    claimed = (
        client.table("generations")
        .update({"status": _PROCESSING, "sent_at": now.isoformat()})
        .eq("id", row["id"])
        .eq("status", _PENDING)
        .execute()
        .data
    )
    return (api_key, claimed[0]) if claimed else None


def _video_prompts(run: VideoRun) -> tuple[str, str]:
    """The prompt Omni gets, and the one for a second try without the Logo's image.

    Each is the User's request, shaped by the Brand Kit.
    """
    row = run.row
    brand_context = brand_kits.prompt_context(run.client, run.brand)
    with_logo_image, without_it = (
        compose_video_prompt(
            user_prompt=row["prompt"],
            brand_context=brand_context,
            aspect_ratio=PRESET_TO_ASPECT_RATIO[row["platform_preset"]],
            with_logo=_shows_logo(run),
            logo_attached=logo_attached,
            with_start_image=row["start_image_generation_id"] is not None,
        )
        for logo_attached in (True, False)
    )
    return with_logo_image, without_it


def _start_image_of(run: VideoRun) -> InlineImage | None:
    """The image a video begins from, or None when it is made from the prompt alone."""
    image_id = run.row["start_image_generation_id"]
    if image_id is None:
        return None
    try:
        image = _find_generation(run.client, run.brand, image_id)
        return InlineImage(read_image(run.client, image), "image/png")
    except (GenerationNotFoundError, StorageException) as exc:
        # Deleting an image removes its file first.
        if isinstance(exc, StorageException) and not _is_already_missing_storage_error(exc):
            raise
        code = "START_IMAGE_DELETED"
        raise ProviderError(code, VIDEO_ERROR_MESSAGES[code]) from exc


def _logo_of(client: Client, brand: OwnedBrand, row: dict) -> InlineImage | None:
    """The Logo a video uses, or None when its Logo Mode uses none or the Brand has none."""
    if LogoModeEnum(row["logo_mode"]) is LogoModeEnum.none or not brand.logo_path:
        return None
    mime_type, _ = guess_type(brand.logo_path)
    try:
        logo = client.storage.from_(settings.STORAGE_BUCKET).download(brand.logo_path)
    except StorageException as exc:
        # Deleting a Logo removes its file first.
        if _is_already_missing_storage_error(exc):
            return None
        raise
    return InlineImage(logo, mime_type)


def _shows_logo(run: VideoRun) -> bool:
    return LogoModeEnum(run.row["logo_mode"]) in _LOGO_PROMPT_MODES and run.logo is not None


def _stamps_logo(row: dict) -> bool:
    return LogoModeEnum(row["logo_mode"]) in _LOGO_STAMP_MODES


def _claim(client: Client, brand: OwnedBrand, row: dict, active_key: dict) -> dict | None:
    """Move the Generation to `processing` and build the Provider request.

    Returns None when the Generation is no longer pending, so it has no work left.
    """
    claimed = (
        client.table("generations")
        .update({"status": _PROCESSING})
        .eq("id", row["id"])
        .eq("status", _PENDING)
        .execute()
        .data
    )
    if not claimed:
        return None

    preset = row["platform_preset"]
    width, height = row["width"], row["height"]
    aspect_ratio = PRESET_TO_ASPECT_RATIO[preset]
    full_prompt = compose_full_prompt(
        user_prompt=row["prompt"],
        brand_context=brand_kits.prompt_context(client, brand),
        platform=build_platform_context(
            preset_id=preset, width=width, height=height, aspect_ratio=aspect_ratio
        ),
        logo_mode=row["logo_mode"],
        brand_has_logo=bool(brand.logo_path),
    )
    return {
        "api_key": read_secret(active_key["vault_secret_id"], client),
        "prompt": full_prompt,
        "width": width,
        "height": height,
        "aspect_ratio": aspect_ratio,
        "model": row["model"],
    }


def _store_image(
    client: Client, brand: OwnedBrand, row: dict, active_key: dict, result: ProviderResult
) -> None:
    """Fit the Provider's image to its Platform Preset, stamp the Logo, store it, finish the row."""
    image_bytes = resize_to_preset(result.image_bytes, row["width"], row["height"])
    bucket = client.storage.from_(settings.STORAGE_BUCKET)
    if _stamps_logo(row):
        image_bytes = apply_watermark(image_bytes, bucket.download(brand.logo_path))

    image_path = _image_path(row)
    bucket.upload(image_path, image_bytes, {"content-type": "image/png", "upsert": "false"})

    finished = _finish(
        client,
        brand,
        row,
        active_key,
        {"image_path": image_path, "provider_request_id": result.request_id},
        _clock.now(),
    )
    if not finished:
        bucket.remove([image_path])


def _store_video(run: VideoRun, video: bytes) -> None:
    """Stamp the Logo if the Logo Mode asks for it, store the clip and its first frame, finish."""
    client, row = run.client, run.row
    name = f"{_folder_of(row)}/{row['id']}.{run.id}"
    video_path, poster_path = f"{name}.mp4", f"{name}.jpg"
    result = {"video_path": video_path, "poster_path": poster_path}
    if _stamps_logo(row):
        if run.logo is None:
            # Only after a restart. The User paid for the clip, so it is kept without a Logo.
            result["warnings"] = [*row["warnings"], _NO_LOGO_TO_STAMP_WARNING]
        else:
            video = stamp_logo(video, run.logo.data)
    poster = first_frame_jpeg(video)
    # Another poller may have finished it meanwhile.
    current = _files_and_status_of(client, row)
    if current is not None and current["status"] == _PROCESSING:
        bucket = client.storage.from_(settings.VIDEO_STORAGE_BUCKET)
        # Upserts, because an earlier try may have stored the same files.
        bucket.upload(poster_path, poster, {"content-type": "image/jpeg", "upsert": "true"})
        bucket.upload(video_path, video, {"content-type": "video/mp4", "upsert": "true"})
        _finish(client, run.brand, row, run.active_key, result, run.clock.now())
    _remove_unused_files(client, row)


def _folder_of(row: dict) -> str:
    return f"brands/{row['brand_id']}/generations"


def _image_path(row: dict) -> str:
    return f"{_folder_of(row)}/{row['id']}.png"


def _uploaded_video_files(client: Client, rows: list[dict]) -> list[str]:
    """The paths of all files in Storage for these videos of one Brand, whichever run made them."""
    folder, ids = _folder_of(rows[0]), {row["id"] for row in rows}
    search = rows[0]["id"] if len(rows) == 1 else ""
    bucket = client.storage.from_(settings.VIDEO_STORAGE_BUCKET)
    paths: list[str] = []
    for offset in count(step=_MOST_FILES_LISTED_AT_ONCE):
        page = bucket.list(
            folder, {"limit": _MOST_FILES_LISTED_AT_ONCE, "offset": offset, "search": search}
        )
        names = [file["name"] for file in page]
        paths += [f"{folder}/{name}" for name in names if name.partition(".")[0] in ids]
        if len(page) < _MOST_FILES_LISTED_AT_ONCE:
            break
    return paths


def _remove_unused_files(client: Client, row: dict) -> None:
    """Remove the files of a video that its row doesn't name, best effort.

    They come from a run that stopped halfway, or that another poller was faster than.
    A video that is still processing keeps them all: another poller may be about to finish it.
    """
    try:
        current = _files_and_status_of(client, row)
        if current is not None and current["status"] == _PROCESSING:
            return
        named = {current["video_path"], current["poster_path"]} if current else set()
        unused = [path for path in _uploaded_video_files(client, [row]) if path not in named]
        if unused:
            client.storage.from_(settings.VIDEO_STORAGE_BUCKET).remove(unused)
    except Exception:
        logger.warning(
            "could not remove unused files of a video generation_id=%s",
            row["id"], exc_info=True,
        )


def _files_and_status_of(client: Client, row: dict) -> dict | None:
    """The status and file paths a video has now, or None when it was deleted."""
    current = (
        client.table("generations")
        .select("status, video_path, poster_path")
        .eq("id", row["id"])
        .maybe_single()
        .execute()
    )
    return current.data if current is not None else None


def _finish(
    client: Client,
    brand: OwnedBrand,
    row: dict,
    active_key: dict,
    result: dict,
    now: datetime,
) -> bool:
    """Move a processing Generation to `succeeded` with its `result` columns.

    False when it was reported as failed (see STUCK_AFTER), deleted, or finished by
    another poller while we worked: the caller then removes files nobody uses.
    """
    generation_id = row["id"]
    now_iso = now.isoformat()
    finished = _update_processing(
        client, generation_id, {"status": _SUCCEEDED, "completed_at": now_iso, **result}
    )
    if not finished:
        logger.warning("generate finished too late generation_id=%s", generation_id)
        return False
    _touch_key(client, active_key["id"], now_iso)
    logger.info("generate success generation_id=%s brand_id=%s", generation_id, brand.id)
    return True


def _update_processing(client: Client, generation_id: str, changes: dict) -> list[dict]:
    """Change the Generation if it is still processing; returns the rows it changed."""
    return (
        client.table("generations")
        .update(changes)
        .eq("id", generation_id)
        .eq("status", _PROCESSING)
        .execute()
        .data
    )


def list_generations(
    client: Client,
    brand: OwnedBrand,
    *,
    provider: str | None = None,
    status: str | None = None,
    platform_preset: str | None = None,
    kind: str | None = None,
    cursor: str | None = None,
) -> GenerationPage:
    """One page of the Brand's history, newest first, narrowed by the filters given."""
    filters = _history_filters(
        provider=provider, status=status, platform_preset=platform_preset, kind=kind
    )

    fail_stuck_generations(client, brand)
    query = client.table("generations").select("*").eq("brand_id", brand.id)
    for column, value in filters.items():
        query = query.eq(column, value)
    if cursor:
        cursor_created_at, cursor_id = decode_cursor(cursor)
        query = query.or_(
            f"created_at.lt.{cursor_created_at},"
            f"and(created_at.eq.{cursor_created_at},id.lt.{cursor_id})"
        )

    rows = (
        query.order("created_at", desc=True)
        .order("id", desc=True)
        .limit(HISTORY_PAGE_SIZE + 1)
        .execute()
        .data
        or []
    )
    has_next = len(rows) > HISTORY_PAGE_SIZE
    rows = rows[:HISTORY_PAGE_SIZE]
    next_cursor = (
        encode_cursor(rows[-1]["created_at"], rows[-1]["id"]) if has_next and rows else None
    )

    logger.info(
        "history list brand_id=%s filters=%s cursor=%s returned=%d has_next=%s",
        brand.id, filters, bool(cursor), len(rows), has_next,
    )
    return GenerationPage(rows=rows, next_cursor=next_cursor)


def count_generations_by_kind(
    client: Client,
    brand: OwnedBrand,
    *,
    provider: str | None = None,
    status: str | None = None,
    platform_preset: str | None = None,
) -> dict[str, int]:
    """How many images and videos the Brand's history has under the same filters."""
    filters = _history_filters(provider=provider, status=status, platform_preset=platform_preset)
    counts = {}
    for kind in GenerationKindEnum:
        query = (
            client.table("generations")
            .select("id", count="exact", head=True)
            .eq("brand_id", brand.id)
            .eq("kind", kind.value)
        )
        for column, value in filters.items():
            query = query.eq(column, value)
        counts[kind.value] = query.execute().count or 0
    return counts


def _history_filters(**filters: str | None) -> dict[str, str]:
    """The filters that were given, by column, once each is a value that exists."""
    given = {column: value for column, value in filters.items() if value is not None}
    for column, value in given.items():
        if value not in _HISTORY_FILTER_VALUES[column]:
            raise InvalidInputError(f"Invalid {column} filter: {value}")
    return given


def get_generation(
    client: Client, brand: OwnedBrand, generation_id: UUID | str, *, clock: Clock = _clock
) -> dict:
    """One Generation of `brand`, in whatever status it is in."""
    row = _find_generation(client, brand, generation_id)
    if _is_stuck(row, clock.now()):
        failed = _mark_stuck(client, row, clock.now())
        row = failed[0] if failed else _find_generation(client, brand, generation_id)
    logger.debug(
        "history detail brand_id=%s generation_id=%s status=%s",
        brand.id, generation_id, row.get("status"),
    )
    return row


def owned_brand_of_generation(
    client: Client, user: User, generation_id: UUID | str
) -> OwnedBrand:
    """The Brand a Generation belongs to, when `user` owns it.

    For callers that know only the Generation id. A Generation of another
    User's Brand reads as GenerationNotFoundError, like a missing one.
    """
    result = (
        client.table("generations")
        .select("brand_id")
        .eq("id", str(generation_id))
        .maybe_single()
        .execute()
    )
    if result is None or result.data is None:
        raise GenerationNotFoundError()
    try:
        return brands.get_owned_brand(client, user, result.data["brand_id"])
    except BrandNotFoundError:
        raise GenerationNotFoundError() from None


def image_url(image_path: str | None) -> str | None:
    """The public URL of a stored Generation image."""
    return public_url(settings.STORAGE_BUCKET, image_path) if image_path else None


def video_url(path: str | None) -> str | None:
    """The public URL of a stored Generation video, or of its first frame."""
    return public_url(settings.VIDEO_STORAGE_BUCKET, path) if path else None


def with_media_urls(row: dict) -> dict:
    """The row as adapters shape it: its stored files as public URLs.

    An image has an `image_url`; a video has a `video_url` and its first frame as
    `poster_url`.

    The response models take the fields they need and drop the rest, the storage
    paths included.
    """
    return {
        **row,
        "image_url": image_url(row.get("image_path")),
        "video_url": video_url(row.get("video_path")),
        "poster_url": video_url(row.get("poster_path")),
    }


def stored_files(row: dict) -> tuple[str, list[str]]:
    """The bucket and paths of the files a Generation has in Storage."""
    if row["kind"] == GenerationKindEnum.video.value:
        bucket, paths = settings.VIDEO_STORAGE_BUCKET, (row["video_path"], row["poster_path"])
    else:
        bucket, paths = settings.STORAGE_BUCKET, (row["image_path"],)
    return bucket, [path for path in paths if path]


def read_image(client: Client, row: dict) -> bytes:
    """The stored PNG of a succeeded Generation."""
    return client.storage.from_(settings.STORAGE_BUCKET).download(row["image_path"])


def read_first_frame(client: Client, row: dict) -> bytes:
    """The stored first frame of a succeeded video, a JPEG."""
    return client.storage.from_(settings.VIDEO_STORAGE_BUCKET).download(row["poster_path"])


def fail_stuck_generations(client: Client, brand: OwnedBrand) -> None:
    """Mark the Brand's Generations that have no work left behind them as failed."""
    _fail_stuck(client, _in_progress(client, brand.id), _clock.now())


def _in_progress(client: Client, brand_id: str | None = None) -> list[dict]:
    """The unfinished Generations of one Brand, or of every Brand, oldest first."""
    query = client.table("generations").select("*").in_("status", list(IN_PROGRESS_STATUSES))
    if brand_id is not None:
        query = query.eq("brand_id", brand_id)
    return query.order("created_at").execute().data or []


def _fail_stuck(client: Client, rows: list[dict], now: datetime) -> None:
    for row in rows:
        if _is_stuck(row, now):
            _mark_stuck(client, row, now)


async def delete_generation(
    client: Client,
    brand: OwnedBrand,
    generation_id: UUID | str,
    *,
    omni: GeminiOmni = _omni,
    run_in_background: BackgroundRunner = run_in_background,
) -> None:
    """Delete a Generation and its stored files.

    Google is asked to stop a video it is still making. That is best effort and runs in
    the background, so the delete neither waits for Google nor fails with it.
    """
    row = await asyncio.to_thread(_delete_row_and_files, client, brand, generation_id)
    await _stop_deleted_videos(client, [row], omni, run_in_background)


async def delete_all_generations(
    client: Client,
    brand: OwnedBrand,
    *,
    omni: GeminiOmni = _omni,
    run_in_background: BackgroundRunner = run_in_background,
) -> None:
    """Delete every Generation of a Brand that is about to be deleted, and their files.

    Files that can't be removed are logged and don't stop it. Google is asked to stop
    the Brand's running videos, as `delete_generation` does.
    """
    rows = await asyncio.to_thread(_delete_rows_and_files, client, brand)
    await _stop_deleted_videos(client, rows, omni, run_in_background)


async def _stop_deleted_videos(
    client: Client, rows: list[dict], omni: GeminiOmni, run_in_background: BackgroundRunner
) -> None:
    """Ask Google to stop the videos it is still making for deleted `rows` of one Brand.

    Best effort. Google is asked in the background, but the key is read now: it is
    deleted right after when the whole Brand goes.
    """
    running = [row for row in rows if _is_at_google(row)]
    if not running:
        return
    try:
        _, api_key = await asyncio.to_thread(_key_for, client, running[0])
    except Exception:
        logger.warning(
            "no key to cancel deleted videos brand_id=%s", running[0]["brand_id"], exc_info=True
        )
        return
    for row in running:
        run_in_background(_cancel(omni, api_key, row["provider_request_id"]))


def _delete_rows_and_files(client: Client, brand: OwnedBrand) -> list[dict]:
    """Delete the Brand's Generations and their files; returns the rows as they were."""
    rows = client.table("generations").select("*").eq("brand_id", brand.id).execute().data or []
    _remove_files(client, rows)
    deleted = client.table("generations").delete().eq("brand_id", brand.id).execute().data or []
    # Again, for a Generation that finished since `rows` were read.
    _remove_files(client, deleted)
    return deleted


def _remove_files(client: Client, rows: list[dict]) -> None:
    """Remove every file these Generations of one Brand can have, best effort.

    That includes the ones their rows don't name: work on a Generation stores its files
    before it says so on the row.
    """
    paths_by_bucket: dict[str, set[str]] = {}
    videos = []
    for row in rows:
        bucket, named = stored_files(row)
        paths_by_bucket.setdefault(bucket, set()).update(named)
        if row["kind"] == GenerationKindEnum.video.value:
            videos.append(row)
        else:
            paths_by_bucket[bucket].add(_image_path(row))
    if videos:
        try:
            uploaded = _uploaded_video_files(client, videos)
            paths_by_bucket[settings.VIDEO_STORAGE_BUCKET].update(uploaded)
        except Exception:
            logger.exception("could not list files of deleted videos")
    for bucket, paths in paths_by_bucket.items():
        for some in batched(sorted(paths), _MOST_FILES_REMOVED_AT_ONCE):
            try:
                client.storage.from_(bucket).remove(list(some))
            except Exception:
                logger.exception("could not remove files of deleted generations paths=%s", some)


def _delete_row_and_files(client: Client, brand: OwnedBrand, generation_id: UUID | str) -> dict:
    """Delete a Generation and its stored files; returns the row as it was."""
    row = _find_generation(client, brand, generation_id)
    brand_id = brand.id

    bucket, paths = stored_files(row)
    if paths:
        try:
            client.storage.from_(bucket).remove(paths)
        except StorageException as exc:
            if not _is_already_missing_storage_error(exc):
                logger.warning(
                    "storage delete failed brand_id=%s generation_id=%s paths=%s error=%s",
                    brand_id, generation_id, paths, exc,
                )
                raise StorageFailedError(
                    "STORAGE_DELETE_FAILED", f"Failed to delete stored {row['kind']}. Please try again."
                ) from exc

    # Storage is removed first so a "deleted" file is never left publicly
    # reachable. If the DB delete then fails, a retry heals it: the storage
    # remove above tolerates an already-missing object.
    try:
        deleted = (
            client.table("generations")
            .delete()
            .eq("id", str(generation_id))
            .eq("brand_id", brand_id)
            .execute()
            .data
        )
    except Exception as exc:
        logger.error(
            "db delete failed after storage removal brand_id=%s generation_id=%s paths=%s error=%s",
            brand_id, generation_id, paths, exc,
        )
        raise StorageFailedError(
            "DELETE_FAILED", "Failed to delete the generation. Please try again."
        ) from exc

    logger.info("generation deleted brand_id=%s generation_id=%s", brand_id, generation_id)
    # Google may have accepted it since `row` was read, or it may have finished.
    row = deleted[0] if deleted else row
    _remove_files(client, [row])
    return row


def encode_cursor(created_at: str, row_id: str) -> str:
    payload = json.dumps({"c": created_at, "i": row_id}, separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode()).decode()


def decode_cursor(cursor: str) -> tuple[str, str]:
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
        created_at, row_id = payload["c"], payload["i"]
        parsed_created_at = datetime.fromisoformat(created_at)
        parsed_id = UUID(row_id)
    except (BinasciiError, UnicodeDecodeError, ValueError, TypeError, KeyError, AttributeError):
        raise InvalidInputError("Invalid cursor") from None
    return parsed_created_at.isoformat(), str(parsed_id)


def _find_generation(client: Client, brand: OwnedBrand, generation_id: UUID | str) -> dict:
    result = (
        client.table("generations")
        .select("*")
        .eq("id", str(generation_id))
        .eq("brand_id", brand.id)
        .maybe_single()
        .execute()
    )
    if result is None or result.data is None:
        raise GenerationNotFoundError()
    return result.data


def _active_key(client: Client, brand_id: str, provider: str) -> dict:
    result = (
        client.table("provider_keys")
        .select("*")
        .eq("brand_id", brand_id)
        .eq("provider", provider)
        .eq("is_active", True)
        .maybe_single()
        .execute()
    )
    if result is None or result.data is None:
        raise MissingProviderKeyError(provider)
    return result.data


def _is_at_google(row: dict) -> bool:
    """Whether the row is a video that Google accepted and Basar has not finished."""
    return (
        row["kind"] == GenerationKindEnum.video.value
        and row["status"] == _PROCESSING
        and row["provider_request_id"] is not None
    )


def _brand_of(client: Client, row: dict) -> OwnedBrand:
    """The Generation's Brand, for work that no User's request is behind."""
    result = client.table("brands").select("*").eq("id", row["brand_id"]).single().execute()
    return OwnedBrand.from_row(result.data)


def _key_for(client: Client, row: dict) -> tuple[dict, str]:
    """The Brand's active Provider Key for a Generation, and its secret."""
    active_key = _active_key(client, row["brand_id"], row["provider"])
    api_key = read_secret(active_key["vault_secret_id"], client)
    if not api_key:
        raise MissingProviderKeyError(row["provider"])
    return active_key, api_key


def _mark_failed(
    client: Client, generation_id: str, code: str, message: str, now: datetime
) -> list[dict]:
    """Fail the Generation if it is still in progress; returns the rows it changed."""
    return (
        client.table("generations")
        .update(_failure(code, message, now))
        .eq("id", str(generation_id))
        .in_("status", list(IN_PROGRESS_STATUSES))
        .execute()
        .data
    )


def _failure(code: str, message: str, now: datetime) -> dict:
    return {
        "status": _FAILED,
        "error_code": code,
        "error_message": (message or "")[:1000],
        "completed_at": now.isoformat(),
    }


def _is_stuck(row: dict, now: datetime) -> bool:
    """Whether the work behind the Generation is gone and nothing can pick it up again."""
    if (
        row["status"] not in IN_PROGRESS_STATUSES
        or row["provider_request_id"]
        or row["id"] in _videos_in_hand
    ):
        return False
    since = datetime.fromisoformat(row["sent_at"] or row["created_at"])
    return now - since > STUCK_AFTER[row["kind"]]


def _mark_stuck(client: Client, row: dict, now: datetime) -> list[dict]:
    """Fail a stuck Generation, unless the Provider accepted it since `row` was read."""
    failed = (
        client.table("generations")
        .update(_failure(STUCK_ERROR_CODE, STUCK_ERROR_MESSAGES[row["kind"]], now))
        .eq("id", row["id"])
        .in_("status", list(IN_PROGRESS_STATUSES))
        .is_("provider_request_id", "null")
        .execute()
        .data
    )
    if failed:
        logger.warning("generation stuck, marked failed generation_id=%s", row["id"])
    return failed


def _touch_key(client: Client, key_id: str, now_iso: str) -> None:
    try:
        client.table("provider_keys").update({"last_used_at": now_iso}).eq("id", key_id).execute()
    except Exception:  # noqa: BLE001 - best effort, logged
        logger.warning("Failed to update last_used_at for key %s (non-critical)", key_id)


def _flag_key_without_video(client: Client, row: dict, key_id: str | None) -> None:
    """Remember that a Gemini key can't make videos: the one with `key_id`.

    After a restart nobody knows which key the video was sent with. Then it is the active
    one, unless that was added after the video started.
    """
    flag = client.table("provider_keys").update(
        {"no_video_access_at": datetime.now(UTC).isoformat()}
    )
    if key_id is not None:
        flag = flag.eq("id", key_id)
    else:
        flag = (
            flag.eq("brand_id", row["brand_id"])
            .eq("provider", row["provider"])
            .eq("is_active", True)
            .lt("created_at", row["created_at"])
        )
    try:
        flag.execute()
    except Exception:  # noqa: BLE001 - best effort, logged
        logger.warning("could not flag the key without video access generation_id=%s", row["id"])


def _is_already_missing_storage_error(exc: Exception) -> bool:
    status_code = str(getattr(exc, "status", ""))
    error_code = str(getattr(exc, "code", "")).lower()
    message = str(getattr(exc, "message", str(exc))).lower()
    return (
        status_code == "404"
        or error_code in {"not_found", "notfound", "object_not_found", "objectnotfound"}
        or "not found" in message
        or "does not exist" in message
    )
