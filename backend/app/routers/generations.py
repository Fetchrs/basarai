from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.auth import User, get_current_user
from app.core.supabase import get_service_client
from app.models.generation import (
    GenerateRequest,
    GenerateVideoRequest,
    GenerationDetailResponse,
    GenerationHistoryItem,
    GenerationHistoryPage,
    GenerationOptions,
    GenerationResponse,
    GenerationStatusEnum,
)
from app.routers.service_adapter import domain_errors_as_http
from app.routers.service_adapter import owned_brand_or_404 as _get_brand_or_404
from app.services import generations as generation_service
from app.services.generations import HISTORY_PAGE_SIZE
from app.services.presets import build_download_filename

router = APIRouter(prefix="/brands/{brand_id}", tags=["generations"])
# The options are the same for every Brand, so they sit outside the Brand's path.
options_router = APIRouter(prefix="/generation-options", tags=["generations"])


# Cursor helpers stay importable here for the web contract tests.
_encode_cursor = generation_service.encode_cursor


def _decode_cursor(cursor: str) -> tuple[str, str]:
    with domain_errors_as_http():
        return generation_service.decode_cursor(cursor)


def _derive_download_filename(shown: dict, brand_name: str) -> str | None:
    if not (shown["image_url"] or shown["video_url"]) or not shown.get("completed_at"):
        return None
    completed_at = shown["completed_at"]
    if isinstance(completed_at, str):
        completed_at = datetime.fromisoformat(completed_at)
    return build_download_filename(
        brand_name=brand_name,
        preset_identifier=shown["platform_preset"],
        completed_at=completed_at,
    )


def _build_response(row: dict, brand_name: str) -> GenerationResponse:
    shown = generation_service.with_media_urls(row)
    return GenerationResponse.model_validate(
        {**shown, "download_filename": _derive_download_filename(shown, brand_name)}
    )


PROMPT_EXCERPT_LENGTH = 120


_build_public_image_url = generation_service.image_url


def _build_prompt_excerpt(prompt: str) -> str:
    if len(prompt) <= PROMPT_EXCERPT_LENGTH:
        return prompt
    return prompt[: PROMPT_EXCERPT_LENGTH - 1].rstrip() + "…"


def _build_history_item(row: dict, brand_name: str) -> GenerationHistoryItem:
    shown = generation_service.with_media_urls(row)
    failed = row.get("status") == GenerationStatusEnum.failed.value
    return GenerationHistoryItem.model_validate(
        {
            **shown,
            "prompt_excerpt": _build_prompt_excerpt(row["prompt"]),
            "download_filename": _derive_download_filename(shown, brand_name),
            "error_message": row.get("error_message") if failed else None,
        }
    )


def _build_detail_response(row: dict, brand_name: str) -> GenerationDetailResponse:
    shown = generation_service.with_media_urls(row)
    return GenerationDetailResponse.model_validate(
        {**shown, "download_filename": _derive_download_filename(shown, brand_name)}
    )


@options_router.get(
    "", response_model=GenerationOptions, dependencies=[Depends(get_current_user)]
)
async def list_generation_options() -> GenerationOptions:
    return generation_service.generation_options()


@router.post("/generate", response_model=GenerationResponse)
async def generate_image(
    brand_id: UUID,
    body: GenerateRequest,
    current_user: User = Depends(get_current_user),
) -> GenerationResponse:
    brand = _get_brand_or_404(brand_id, current_user)
    with domain_errors_as_http():
        row = await generation_service.start_generation(get_service_client(), brand, body)
    return _build_response(row, brand.name)


@router.post("/generate-video", response_model=GenerationResponse)
async def generate_video(
    brand_id: UUID,
    body: GenerateVideoRequest,
    current_user: User = Depends(get_current_user),
) -> GenerationResponse:
    brand = _get_brand_or_404(brand_id, current_user)
    with domain_errors_as_http():
        row = await generation_service.start_video_generation(get_service_client(), brand, body)
    return _build_response(row, brand.name)


@router.get("/generations", response_model=GenerationHistoryPage)
async def list_generation_history(
    brand_id: UUID,
    current_user: User = Depends(get_current_user),
    provider: str | None = Query(None),
    status: str | None = Query(None),
    platform_preset: str | None = Query(None),
    kind: str | None = Query(None),
    cursor: str | None = Query(None),
) -> GenerationHistoryPage:
    brand = _get_brand_or_404(brand_id, current_user)
    client = get_service_client()
    # The counts label the kind tabs, so they follow every filter but the kind.
    filters = {"provider": provider, "status": status, "platform_preset": platform_preset}
    with domain_errors_as_http():
        page = generation_service.list_generations(
            client, brand, **filters, kind=kind, cursor=cursor
        )
        counts = generation_service.count_generations_by_kind(client, brand, **filters)
    return GenerationHistoryPage(
        items=[_build_history_item(row, brand.name) for row in page.rows],
        counts=counts,
        next_cursor=page.next_cursor,
        page_size=HISTORY_PAGE_SIZE,
    )


@router.get("/generations/{generation_id}", response_model=GenerationDetailResponse)
async def get_generation_detail(
    brand_id: UUID,
    generation_id: UUID,
    current_user: User = Depends(get_current_user),
) -> GenerationDetailResponse:
    brand = _get_brand_or_404(brand_id, current_user)
    with domain_errors_as_http():
        row = generation_service.get_generation(get_service_client(), brand, generation_id)
    return _build_detail_response(row, brand.name)


@router.delete("/generations/{generation_id}", status_code=204)
async def delete_generation(
    brand_id: UUID,
    generation_id: UUID,
    current_user: User = Depends(get_current_user),
) -> None:
    brand = _get_brand_or_404(brand_id, current_user)
    with domain_errors_as_http():
        await generation_service.delete_generation(get_service_client(), brand, generation_id)
