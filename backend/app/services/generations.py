"""Generations: start one, read and page through history, delete one.

Each function takes a Brand row from `brands.get_owned_brand`; a Generation that
belongs to another Brand reads as GenerationNotFoundError. Rows are returned as
stored; adapters shape them for their callers.
"""

import asyncio
import base64
import json
import logging
from binascii import Error as BinasciiError
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID, uuid4

from storage3.exceptions import StorageException
from supabase import Client

from app.config import settings
from app.core.vault import read_secret
from app.models.generation import GenerateRequest, LogoModeEnum, ProviderEnum
from app.services.error_mapping import classify_provider_error
from app.services.errors import (
    GenerationNotFoundError,
    InvalidInputError,
    LogoRequiredError,
    MissingProviderKeyError,
    ProviderFailedError,
    StorageFailedError,
    UnexpectedError,
    parse_input,
)
from app.services.postprocess import resize_to_preset
from app.services.presets import MODEL_FOR_PROVIDER, PLATFORM_PRESETS, PRESET_TO_ASPECT_RATIO
from app.services.prompt_composer import BrandContext, build_platform_context, compose_full_prompt
from app.services.providers.base import ProviderError, ProviderResult
from app.services.providers.gemini_image import gemini_generate
from app.services.providers.openai_image import openai_generate
from app.services.watermark import apply_watermark

logger = logging.getLogger(__name__)

HISTORY_PAGE_SIZE = 24
# History shows only finished Generations for now.
HISTORY_STATUSES = ("succeeded", "failed")
PROVIDER_TIMEOUT_SECONDS = 120.0

_LOGO_STAMP_MODES = (LogoModeEnum.watermark, LogoModeEnum.both)


@dataclass(frozen=True)
class GenerationPage:
    rows: list[dict]
    next_cursor: str | None


ProviderCall = Callable[..., Awaitable[ProviderResult]]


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


async def start_generation(
    client: Client,
    brand: dict,
    request: GenerateRequest | dict,
    *,
    call_provider: ProviderCall = call_provider,
) -> dict:
    """Make one Generation for `brand` and return its finished row."""
    body = parse_input(GenerateRequest, request)
    brand_id = brand["id"]
    brand_has_logo = bool(brand.get("logo_path"))

    if body.logo_mode in _LOGO_STAMP_MODES and not brand_has_logo:
        raise LogoRequiredError()

    preset_w, preset_h, _label = PLATFORM_PRESETS[body.platform_preset.value]
    active_key = _active_key(client, brand_id, body.provider.value)

    aspect_ratio = PRESET_TO_ASPECT_RATIO[body.platform_preset.value]
    platform = build_platform_context(
        preset_id=body.platform_preset.value,
        width=preset_w,
        height=preset_h,
        aspect_ratio=aspect_ratio,
    )
    brand_context = _brand_kit_context(client, brand_id, brand["name"])

    generation_id = uuid4()
    resolved_model = MODEL_FOR_PROVIDER[body.provider.value]

    client.table("generations").insert(
        {
            "id": str(generation_id),
            "brand_id": brand_id,
            "prompt": body.prompt,
            "provider": body.provider.value,
            "model": resolved_model,
            "platform_preset": body.platform_preset.value,
            "width": preset_w,
            "height": preset_h,
            "logo_mode": body.logo_mode.value,
            "status": "pending",
        }
    ).execute()

    logger.info(
        "generate start generation_id=%s brand_id=%s provider=%s preset=%s logo_mode=%s",
        generation_id, brand_id, body.provider.value,
        body.platform_preset.value, body.logo_mode.value,
    )

    try:
        client.table("generations").update({"status": "processing"}).eq(
            "id", str(generation_id)
        ).execute()

        full_prompt = compose_full_prompt(
            user_prompt=body.prompt,
            brand_context=brand_context,
            platform=platform,
            logo_mode=body.logo_mode.value,
            brand_has_logo=brand_has_logo,
        )
        api_key = read_secret(active_key["vault_secret_id"], client)

        result = await call_provider(
            body.provider,
            api_key=api_key,
            prompt=full_prompt,
            width=preset_w,
            height=preset_h,
            aspect_ratio=aspect_ratio,
            model=resolved_model,
        )

        image_bytes = resize_to_preset(result.image_bytes, preset_w, preset_h)
        if body.logo_mode in _LOGO_STAMP_MODES:
            logo_bytes = client.storage.from_(settings.STORAGE_BUCKET).download(
                brand["logo_path"]
            )
            image_bytes = apply_watermark(image_bytes, logo_bytes)

        image_path = f"brands/{brand_id}/generations/{generation_id}.png"
        client.storage.from_(settings.STORAGE_BUCKET).upload(
            image_path,
            image_bytes,
            {"content-type": "image/png", "upsert": "false"},
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        updated = (
            client.table("generations")
            .update(
                {
                    "status": "succeeded",
                    "image_path": image_path,
                    "provider_request_id": result.request_id,
                    "completed_at": now_iso,
                }
            )
            .eq("id", str(generation_id))
            .execute()
        )
        _touch_key(client, active_key["id"], now_iso)

        row = updated.data[0] if updated.data else None
        if row is None:
            row = _refetch(client, generation_id)
        if row is None:
            logger.error(
                "No row data for succeeded generation %s brand_id=%s; constructing minimal row",
                generation_id, brand_id,
            )
            row = {
                "id": str(generation_id),
                "prompt": body.prompt,
                "provider": body.provider.value,
                "model": resolved_model,
                "platform_preset": body.platform_preset.value,
                "width": preset_w,
                "height": preset_h,
                "logo_mode": body.logo_mode.value,
                "status": "succeeded",
                "image_path": image_path,
                "error_code": None,
                "error_message": None,
                "created_at": now_iso,
                "completed_at": now_iso,
            }
        logger.info("generate success generation_id=%s brand_id=%s", generation_id, brand_id)
        return row

    except ProviderError as e:
        _mark_failed(client, generation_id, e.code, e.user_message)
        logger.info(
            "generate failed code=%s generation_id=%s brand_id=%s",
            e.code, generation_id, brand_id,
        )
        raise ProviderFailedError(e.code, e.user_message) from e
    except Exception as e:
        logger.exception(
            "generate pipeline unexpected error generation_id=%s brand_id=%s",
            generation_id, brand_id,
        )
        _mark_failed(client, generation_id, "INTERNAL_ERROR", "Internal error")
        raise UnexpectedError() from e


def list_generations(
    client: Client,
    brand: dict,
    *,
    provider: str | None = None,
    status: str | None = None,
    cursor: str | None = None,
) -> GenerationPage:
    """One page of the Brand's history, newest first, filterable by Provider and status."""
    if provider is not None and provider not in {p.value for p in ProviderEnum}:
        raise InvalidInputError(f"Invalid provider filter: {provider}")
    if status is not None and status not in HISTORY_STATUSES:
        raise InvalidInputError(f"Invalid status filter: {status}")

    query = (
        client.table("generations")
        .select("*")
        .eq("brand_id", brand["id"])
        .in_("status", list(HISTORY_STATUSES))
    )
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
        brand["id"], provider, status, bool(cursor), len(rows), has_next,
    )
    return GenerationPage(rows=rows, next_cursor=next_cursor)


def get_generation(client: Client, brand: dict, generation_id: UUID | str) -> dict:
    """One finished Generation of `brand`."""
    row = _find_generation(client, brand, generation_id)
    # A non-terminal row (in flight, or left stuck by a crash) is not part of history.
    if row["status"] not in HISTORY_STATUSES:
        raise GenerationNotFoundError()
    logger.info(
        "history detail brand_id=%s generation_id=%s status=%s",
        brand["id"], generation_id, row.get("status"),
    )
    return row


def delete_generation(client: Client, brand: dict, generation_id: UUID | str) -> None:
    """Delete a Generation and its stored image."""
    row = _find_generation(client, brand, generation_id)
    brand_id = brand["id"]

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


def _find_generation(client: Client, brand: dict, generation_id: UUID | str) -> dict:
    result = (
        client.table("generations")
        .select("*")
        .eq("id", str(generation_id))
        .eq("brand_id", brand["id"])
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


def _brand_kit_context(client: Client, brand_id: str, brand_name: str) -> BrandContext | None:
    """The Brand Kit as prompt context, only when it is complete."""
    result = (
        client.table("brand_kits")
        .select("tagline, tone, audience, colors, avoid_words, status")
        .eq("brand_id", brand_id)
        .maybe_single()
        .execute()
    )
    if result is None or result.data is None:
        return None
    row = result.data
    if row.get("status") != "complete":
        return None
    return BrandContext(
        name=brand_name,
        tagline=row.get("tagline"),
        tone=row.get("tone"),
        audience=row.get("audience"),
        colors=row.get("colors") or [],
        avoid_words=row.get("avoid_words"),
    )


def _mark_failed(client: Client, generation_id: UUID, code: str, message: str) -> None:
    client.table("generations").update(
        {
            "status": "failed",
            "error_code": code,
            "error_message": (message or "")[:1000],
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }
    ).eq("id", str(generation_id)).execute()


def _touch_key(client: Client, key_id: str, now_iso: str) -> None:
    try:
        client.table("provider_keys").update({"last_used_at": now_iso}).eq("id", key_id).execute()
    except Exception:
        logger.warning("Failed to update last_used_at for key %s (non-critical)", key_id)


def _refetch(client: Client, generation_id: UUID) -> dict | None:
    try:
        return (
            client.table("generations")
            .select("*")
            .eq("id", str(generation_id))
            .single()
            .execute()
            .data
        )
    except Exception:
        logger.warning("Failed to re-fetch generation %s after success update", generation_id)
        return None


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
