import io
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile, status
from PIL import Image

from app.config import settings
from app.core.auth import User, get_current_user
from app.core.supabase import get_service_client
from app.core.vault import delete_secret
from app.models.brand import (
    BrandListItem,
    BrandResponse,
    CreateBrandRequest,
    DeleteBrandRequest,
    LogoUploadResponse,
    UpdateBrandRequest,
)
from app.models.generation import GenerationStatusEnum
from app.routers.service_adapter import (
    domain_errors_as_http,
    error_response,
    owned_brand_or_404,
)
from app.services import brands as brand_service
from app.services.brands import brand_logo_url
from app.services.generations import stored_files

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/brands", tags=["brands"])


@router.post("", response_model=BrandResponse, status_code=status.HTTP_201_CREATED)
async def create_brand(
    body: CreateBrandRequest, current_user: User = Depends(get_current_user)
):
    with domain_errors_as_http():
        return brand_service.create_brand(get_service_client(), current_user, body.name)


@router.get("", response_model=list[BrandListItem])
async def list_brands(current_user: User = Depends(get_current_user)):
    with domain_errors_as_http():
        return brand_service.list_brands(get_service_client(), current_user)


@router.get("/{brand_id}", response_model=BrandResponse)
async def get_brand(brand_id: UUID, current_user: User = Depends(get_current_user)):
    with domain_errors_as_http():
        return brand_service.get_brand(get_service_client(), current_user, brand_id)


@router.patch("/{brand_id}", response_model=BrandResponse)
async def update_brand(
    brand_id: UUID,
    body: UpdateBrandRequest,
    current_user: User = Depends(get_current_user),
):
    with domain_errors_as_http():
        return brand_service.rename_brand(
            get_service_client(), current_user, brand_id, body.name
        )


@router.delete("/{brand_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_brand(
    brand_id: UUID,
    body: DeleteBrandRequest,
    current_user: User = Depends(get_current_user),
):
    brand = owned_brand_or_404(brand_id, current_user)
    if body.confirm_name != brand.name:
        raise error_response(
            400, "NAME_MISMATCH", "Confirmation name does not match brand name"
        )
    client = get_service_client()

    # Step 1: Delete the Generations' images and videos from storage
    gen_result = (
        client.table("generations")
        .select("kind,image_path,video_path,poster_path")
        .eq("brand_id", str(brand_id))
        .eq("status", GenerationStatusEnum.succeeded.value)
        .execute()
    )
    for gen in gen_result.data or []:
        bucket, paths = stored_files(gen)
        try:
            client.storage.from_(bucket).remove(paths)
        except Exception as e:  # noqa: BLE001 - best effort, logged
            logger.warning(f"Failed to delete generation files {paths}: {e}")

    # Step 2: Delete brand logo from storage
    if brand.logo_path:
        try:
            client.storage.from_(settings.STORAGE_BUCKET).remove([brand.logo_path])
        except Exception as e:  # noqa: BLE001 - best effort, logged
            logger.warning(f"Failed to delete logo {brand.logo_path}: {e}")

    # Step 3: Delete Vault secrets for provider keys
    keys_result = (
        client.table("provider_keys")
        .select("vault_secret_id")
        .eq("brand_id", str(brand_id))
        .execute()
    )
    for key in keys_result.data or []:
        try:
            delete_secret(key["vault_secret_id"])
        except Exception as e:  # noqa: BLE001 - best effort, logged
            logger.warning(f"Failed to delete vault secret: {e}")

    # Step 4: Delete the brand row (DB cascade handles related tables)
    client.table("brands").delete().eq("id", str(brand_id)).execute()


@router.post("/{brand_id}/logo", response_model=LogoUploadResponse)
async def upload_logo(
    brand_id: UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    brand = owned_brand_or_404(brand_id, current_user)

    file_bytes = await file.read()
    if len(file_bytes) > 5 * 1024 * 1024:
        raise error_response(400, "VALIDATION_ERROR", "File size exceeds 5 MB limit")

    try:
        img = Image.open(io.BytesIO(file_bytes))
        img.thumbnail((512, 512))
    except Exception as e:
        logger.warning(f"Image processing failed: {e}")
        raise error_response(400, "VALIDATION_ERROR", "Invalid or corrupted image file") from e

    # Validate actual image format (don't trust client content_type)
    allowed_formats = {"PNG": ("png", "image/png"), "JPEG": ("jpg", "image/jpeg"), "WEBP": ("webp", "image/webp")}
    if img.format not in allowed_formats:
        raise error_response(
            400, "INVALID_FILE_TYPE", "Only PNG, JPG, and WebP images are accepted"
        )
    ext, mime_type = allowed_formats[img.format]

    output = io.BytesIO()
    img.save(output, format=img.format)
    resized_bytes = output.getvalue()

    storage_path = f"brands/{brand_id}/logo.{ext}"

    client = get_service_client()
    old_logo_path = brand.logo_path

    client.storage.from_(settings.STORAGE_BUCKET).upload(
        storage_path, resized_bytes, {"content-type": mime_type, "upsert": "true"}
    )

    try:
        update_result = client.table("brands").update({"logo_path": storage_path}).eq(
            "id", str(brand_id)
        ).execute()
    except Exception:
        if old_logo_path != storage_path:
            try:
                client.storage.from_(settings.STORAGE_BUCKET).remove([storage_path])
            except Exception as cleanup_err:  # noqa: BLE001 - best effort, logged
                logger.warning(f"Failed to clean up uploaded logo after DB error: {cleanup_err}")
        raise

    if old_logo_path and old_logo_path != storage_path:
        try:
            client.storage.from_(settings.STORAGE_BUCKET).remove([old_logo_path])
        except Exception as e:  # noqa: BLE001 - best effort, logged
            logger.warning(f"Failed to delete old logo {old_logo_path}: {e}")

    if not update_result.data:
        try:
            client.storage.from_(settings.STORAGE_BUCKET).remove([storage_path])
        except Exception as cleanup_err:  # noqa: BLE001 - best effort, logged
            logger.warning(
                f"Failed to clean up uploaded logo after missing brand update: {cleanup_err}"
            )
        raise error_response(404, "BRAND_NOT_FOUND", "Brand not found")

    updated_row = update_result.data[0]
    return LogoUploadResponse(
        logo_url=brand_logo_url(storage_path, updated_row.get("updated_at"))
    )


@router.delete("/{brand_id}/logo", status_code=status.HTTP_204_NO_CONTENT)
async def delete_logo(brand_id: UUID, current_user: User = Depends(get_current_user)):
    brand = owned_brand_or_404(brand_id, current_user)
    if not brand.logo_path:
        raise error_response(404, "LOGO_NOT_FOUND", "Brand has no logo to delete")

    client = get_service_client()
    try:
        client.storage.from_(settings.STORAGE_BUCKET).remove([brand.logo_path])
    except Exception as e:  # noqa: BLE001 - best effort, logged
        logger.warning(f"Failed to delete logo from storage: {e}")
    client.table("brands").update({"logo_path": None}).eq(
        "id", str(brand_id)
    ).execute()
