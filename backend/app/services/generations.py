"""Generations: start one, read and page through history, delete one.

Starting a Generation stores it as `pending` and returns; a background task makes
the image and moves the row through `processing` to `succeeded` or `failed`.

Each function takes the OwnedBrand from `brands.get_owned_brand`; a Generation
that belongs to another Brand reads as GenerationNotFoundError. Rows are returned as
stored; adapters shape them for their callers.
"""

import asyncio
import base64
import json
import logging
from binascii import Error as BinasciiError
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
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
    GenerationOptions,
    GenerationStatusEnum,
    LogoModeEnum,
    PlatformPresetChoice,
    ProviderEnum,
    VideoLengthChoice,
)
from app.services.error_mapping import classify_provider_error
from app.services import brand_kits, brands
from app.services.brands import OwnedBrand
from app.services.errors import (
    BrandNotFoundError,
    GenerationLimitReachedError,
    GenerationNotFoundError,
    InvalidInputError,
    LogoRequiredError,
    MissingProviderKeyError,
    StorageFailedError,
    parse_input,
)
from app.services.postprocess import resize_to_preset
from app.services.presets import (
    MODEL_FOR_PROVIDER,
    PLATFORM_PRESETS,
    PRESET_TO_ASPECT_RATIO,
    VIDEO_LENGTHS_SECONDS,
    video_cost_estimate_usd,
)
from app.services.prompt_composer import build_platform_context, compose_full_prompt
from app.services.providers.base import ProviderError, ProviderResult
from app.services.providers.gemini_image import gemini_generate
from app.services.providers.openai_image import openai_generate
from app.services.watermark import apply_watermark

logger = logging.getLogger(__name__)

HISTORY_PAGE_SIZE = 24
_PENDING = GenerationStatusEnum.pending.value
_PROCESSING = GenerationStatusEnum.processing.value
_SUCCEEDED = GenerationStatusEnum.succeeded.value
_FAILED = GenerationStatusEnum.failed.value
IN_PROGRESS_STATUSES = (_PENDING, _PROCESSING)
PROVIDER_TIMEOUT_SECONDS = 120.0
# Background work dies with the process. A Generation still in progress this long
# after it was created has no work left behind it, so it reads as failed.
STUCK_AFTER = timedelta(seconds=PROVIDER_TIMEOUT_SECONDS + 120)
STUCK_ERROR_CODE = "INTERRUPTED"
STUCK_ERROR_MESSAGE = "This Generation stopped before it finished. Please try again."
# How many Generations one User may have in progress at once, across all their Brands.
IN_PROGRESS_LIMIT = 3

_PROVIDER_LABELS = {ProviderEnum.openai: "OpenAI", ProviderEnum.gemini: "Gemini"}
_LOGO_MODE_LABELS = {
    LogoModeEnum.none: "Leave the Logo out",
    LogoModeEnum.prompt: "Describe the Logo in the prompt",
    LogoModeEnum.watermark: "Stamp the Logo on as a watermark",
    LogoModeEnum.both: "Describe the Logo in the prompt and stamp it on",
}
_LOGO_STAMP_MODES = (LogoModeEnum.watermark, LogoModeEnum.both)


@dataclass(frozen=True)
class GenerationPage:
    rows: list[dict]
    next_cursor: str | None


ProviderCall = Callable[..., Awaitable[ProviderResult]]
BackgroundRunner = Callable[[Coroutine[Any, Any, None]], None]

# Strong references, so running Generations are not garbage-collected mid-flight.
_background_tasks: set[asyncio.Task] = set()


def generation_options() -> GenerationOptions:
    """The values a Generation accepts, the same for every Brand."""
    return GenerationOptions(
        providers=[Choice(id=p.value, label=_PROVIDER_LABELS[p]) for p in ProviderEnum],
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
    except asyncio.TimeoutError as exc:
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

    row = await asyncio.to_thread(_insert_pending, client, brand.id, body)
    logger.info(
        "generate start generation_id=%s brand_id=%s provider=%s preset=%s logo_mode=%s",
        row["id"], brand.id, body.provider.value,
        body.platform_preset.value, body.logo_mode.value,
    )
    run_in_background(_make_image(client, brand, row, active_key, call_provider))
    return row


def _insert_pending(client: Client, brand_id: str, body: GenerateRequest) -> dict:
    """Store a pending Generation unless the Brand's owner is at IN_PROGRESS_LIMIT.

    The database function counts and inserts under a per-owner lock, so parallel
    starts cannot slip past the limit. Stuck rows (see STUCK_AFTER) don't count.
    """
    preset = PLATFORM_PRESETS[body.platform_preset.value]
    stuck_before = datetime.now(timezone.utc) - STUCK_AFTER
    rows = (
        client.rpc(
            "insert_pending_generation",
            {
                "p_id": str(uuid4()),
                "p_brand_id": brand_id,
                "p_prompt": body.prompt,
                "p_provider": body.provider.value,
                "p_model": MODEL_FOR_PROVIDER[body.provider.value],
                "p_platform_preset": body.platform_preset.value,
                "p_width": preset.width,
                "p_height": preset.height,
                "p_logo_mode": body.logo_mode.value,
                "p_limit": IN_PROGRESS_LIMIT,
                "p_stuck_before": stuck_before.isoformat(),
            },
        )
        .execute()
        .data
    )
    if not rows:
        raise GenerationLimitReachedError(IN_PROGRESS_LIMIT)
    return rows[0]


async def _make_image(
    client: Client, brand: OwnedBrand, row: dict, active_key: dict, call_provider: ProviderCall
) -> None:
    """Drive a pending Generation to `succeeded` or `failed`. Never raises.

    Everything but the Provider call is blocking (database, Vault, storage, image
    processing), so it runs in a worker thread and the event loop stays free.
    """
    generation_id = row["id"]
    brand_id = brand.id
    try:
        request = await asyncio.to_thread(_claim, client, brand, row, active_key)
        if request is None:
            logger.warning("generate skipped, no longer pending generation_id=%s", generation_id)
            return
        result = await call_provider(ProviderEnum(row["provider"]), **request)
        await asyncio.to_thread(_store_image, client, brand, row, active_key, result)
    except ProviderError as e:
        await asyncio.to_thread(_mark_failed, client, generation_id, e.code, e.user_message)
        logger.info(
            "generate failed code=%s generation_id=%s brand_id=%s",
            e.code, generation_id, brand_id,
        )
    except Exception:
        logger.exception(
            "generate pipeline unexpected error generation_id=%s brand_id=%s",
            generation_id, brand_id,
        )
        try:
            await asyncio.to_thread(
                _mark_failed, client, generation_id, "INTERNAL_ERROR", "Internal error"
            )
        except Exception:
            logger.exception("could not mark generation failed generation_id=%s", generation_id)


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
    generation_id = row["id"]
    image_bytes = resize_to_preset(result.image_bytes, row["width"], row["height"])
    bucket = client.storage.from_(settings.STORAGE_BUCKET)
    if LogoModeEnum(row["logo_mode"]) in _LOGO_STAMP_MODES:
        image_bytes = apply_watermark(image_bytes, bucket.download(brand.logo_path))

    image_path = f"brands/{brand.id}/generations/{generation_id}.png"
    bucket.upload(image_path, image_bytes, {"content-type": "image/png", "upsert": "false"})

    now_iso = datetime.now(timezone.utc).isoformat()
    finished = (
        client.table("generations")
        .update(
            {
                "status": _SUCCEEDED,
                "image_path": image_path,
                "provider_request_id": result.request_id,
                "completed_at": now_iso,
            }
        )
        .eq("id", generation_id)
        .eq("status", _PROCESSING)
        .execute()
        .data
    )
    if not finished:
        # Reported as failed while we worked (see STUCK_AFTER); keep no orphan image.
        logger.warning("generate finished too late generation_id=%s", generation_id)
        bucket.remove([image_path])
        return
    _touch_key(client, active_key["id"], now_iso)
    logger.info("generate success generation_id=%s brand_id=%s", generation_id, brand.id)


def list_generations(
    client: Client,
    brand: OwnedBrand,
    *,
    provider: str | None = None,
    status: str | None = None,
    cursor: str | None = None,
) -> GenerationPage:
    """One page of the Brand's history, newest first, filterable by Provider and status."""
    if provider is not None and provider not in {p.value for p in ProviderEnum}:
        raise InvalidInputError(f"Invalid provider filter: {provider}")
    if status is not None and status not in {s.value for s in GenerationStatusEnum}:
        raise InvalidInputError(f"Invalid status filter: {status}")

    fail_stuck_generations(client, brand)
    query = client.table("generations").select("*").eq("brand_id", brand.id)
    if provider:
        query = query.eq("provider", provider)
    if status:
        query = query.eq("status", status)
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
        "history list brand_id=%s provider=%s status=%s cursor=%s returned=%d has_next=%s",
        brand.id, provider, status, bool(cursor), len(rows), has_next,
    )
    return GenerationPage(rows=rows, next_cursor=next_cursor)


def get_generation(client: Client, brand: OwnedBrand, generation_id: UUID | str) -> dict:
    """One Generation of `brand`, in whatever status it is in."""
    row = _find_generation(client, brand, generation_id)
    if _is_stuck(row):
        failed = _mark_failed(client, row["id"], STUCK_ERROR_CODE, STUCK_ERROR_MESSAGE)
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
    return public_url(image_path) if image_path else None


def with_media_urls(row: dict) -> dict:
    """The row as adapters shape it: its stored image as `image_url`.

    `video_url` is always null until videos can be made and have a bucket to be
    served from. The response models take the fields they need and drop the
    rest, the storage paths included.
    """
    return {**row, "image_url": image_url(row.get("image_path")), "video_url": None}


def read_image(client: Client, row: dict) -> bytes:
    """The stored PNG of a succeeded Generation."""
    return client.storage.from_(settings.STORAGE_BUCKET).download(row["image_path"])


def fail_stuck_generations(client: Client, brand: OwnedBrand) -> None:
    """Mark the Brand's Generations in progress for longer than STUCK_AFTER as failed."""
    cutoff = datetime.now(timezone.utc) - STUCK_AFTER
    stuck = (
        client.table("generations")
        .update(_failure(STUCK_ERROR_CODE, STUCK_ERROR_MESSAGE))
        .eq("brand_id", brand.id)
        .in_("status", list(IN_PROGRESS_STATUSES))
        .lt("created_at", cutoff.isoformat())
        .execute()
        .data
    )
    for row in stuck or []:
        logger.warning("generation stuck, marked failed generation_id=%s", row["id"])


def delete_generation(client: Client, brand: OwnedBrand, generation_id: UUID | str) -> None:
    """Delete a Generation and its stored image."""
    row = _find_generation(client, brand, generation_id)
    brand_id = brand.id

    image_path = row.get("image_path")
    if image_path:
        try:
            client.storage.from_(settings.STORAGE_BUCKET).remove([image_path])
        except StorageException as exc:
            if not _is_already_missing_storage_error(exc):
                logger.warning(
                    "storage delete failed brand_id=%s generation_id=%s path=%s error=%s",
                    brand_id, generation_id, image_path, exc,
                )
                raise StorageFailedError(
                    "STORAGE_DELETE_FAILED", "Failed to delete stored image. Please try again."
                ) from exc

    # Storage is removed first so a "deleted" image is never left publicly
    # reachable. If the DB delete then fails, a retry heals it: the storage
    # remove above tolerates an already-missing object.
    try:
        client.table("generations").delete().eq("id", str(generation_id)).eq(
            "brand_id", brand_id
        ).execute()
    except Exception as exc:
        logger.error(
            "db delete failed after storage removal brand_id=%s generation_id=%s path=%s error=%s",
            brand_id, generation_id, image_path, exc,
        )
        raise StorageFailedError(
            "DELETE_FAILED", "Failed to delete the generation. Please try again."
        ) from exc

    logger.info("generation deleted brand_id=%s generation_id=%s", brand_id, generation_id)


def encode_cursor(created_at: str, row_id: str) -> str:
    payload = json.dumps({"c": created_at, "i": row_id}, separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode()).decode()


def decode_cursor(cursor: str) -> tuple[str, str]:
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
        created_at, row_id = payload["c"], payload["i"]
        parsed_created_at = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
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


def _mark_failed(client: Client, generation_id: str, code: str, message: str) -> list[dict]:
    """Fail the Generation if it is still in progress; returns the rows it changed."""
    return (
        client.table("generations")
        .update(_failure(code, message))
        .eq("id", str(generation_id))
        .in_("status", list(IN_PROGRESS_STATUSES))
        .execute()
        .data
    )


def _failure(code: str, message: str) -> dict:
    return {
        "status": _FAILED,
        "error_code": code,
        "error_message": (message or "")[:1000],
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }


def _is_stuck(row: dict) -> bool:
    if row["status"] not in IN_PROGRESS_STATUSES:
        return False
    created_at = datetime.fromisoformat(row["created_at"].replace("Z", "+00:00"))
    return datetime.now(timezone.utc) - created_at > STUCK_AFTER


def _touch_key(client: Client, key_id: str, now_iso: str) -> None:
    try:
        client.table("provider_keys").update({"last_used_at": now_iso}).eq("id", key_id).execute()
    except Exception:
        logger.warning("Failed to update last_used_at for key %s (non-critical)", key_id)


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
