from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.auth import User, get_current_user
from app.core.supabase import get_service_client
from app.models.kit import KitResponse, UpsertKitRequest
from app.routers.service_adapter import (
    domain_errors_as_http,
    owned_brand_or_404,
)
from app.services import brand_kits

router = APIRouter(prefix="/brands/{brand_id}/kit", tags=["brand-kit"])


@router.get("", response_model=KitResponse)
async def get_kit(brand_id: UUID, current_user: User = Depends(get_current_user)):
    brand = owned_brand_or_404(brand_id, current_user)
    with domain_errors_as_http():
        return brand_kits.get_brand_kit(get_service_client(), brand)


@router.put("", response_model=KitResponse)
async def upsert_kit(
    brand_id: UUID,
    body: UpsertKitRequest,
    current_user: User = Depends(get_current_user),
):
    brand = owned_brand_or_404(brand_id, current_user)
    with domain_errors_as_http():
        return brand_kits.update_brand_kit(get_service_client(), brand, body.answers)
