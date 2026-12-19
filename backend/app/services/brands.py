"""Brands: the ownership gate and the Brand rules shared by every adapter.

`get_owned_brand` is the only place that decides whether a User may touch a
Brand. Functions scoped to one Brand (Brand Kit, Generations) take the row it
returns.
"""

from contextlib import contextmanager
from urllib.parse import urlencode
from uuid import UUID

from postgrest.exceptions import APIError
from supabase import Client

from app.config import settings
from app.core.auth import User
from app.models.brand import BrandListItem, BrandResponse, CreateBrandRequest
from app.services.errors import BrandNotFoundError, ConflictError, parse_input


def get_owned_brand(client: Client, user: User, brand_id: UUID | str) -> dict:
    """Return the Brand row if `user` owns it; otherwise raise BrandNotFoundError."""
    result = (
        client.table("brands")
        .select("*")
        .eq("id", str(brand_id))
        .eq("owner_user_id", user.id)
        .maybe_single()
        .execute()
    )
    if result is None or result.data is None:
        raise BrandNotFoundError()
    return result.data


def get_brand(client: Client, user: User, brand_id: UUID | str) -> BrandResponse:
    brand = get_owned_brand(client, user, brand_id)
    return _brand_response(brand, _kit_status(client, brand["id"]))


def list_brands(client: Client, user: User) -> list[BrandListItem]:
    result = (
        client.table("brands")
        .select("*")
        .eq("owner_user_id", user.id)
        .order("created_at", desc=True)
        .execute()
    )
    rows = result.data or []
    kit_statuses: dict[str, str] = {}
    if rows:
        kit_result = (
            client.table("brand_kits")
            .select("brand_id, status")
            .in_("brand_id", [row["id"] for row in rows])
            .execute()
        )
        kit_statuses = {k["brand_id"]: k["status"] for k in kit_result.data or []}

    return [
        BrandListItem(
            id=row["id"],
            name=row["name"],
            logo_url=brand_logo_url(row.get("logo_path"), row.get("updated_at")),
            kit_status=kit_statuses.get(row["id"], "not_started"),
            created_at=row["created_at"],
        )
        for row in rows
    ]


def create_brand(client: Client, user: User, name: str) -> BrandResponse:
    name = _valid_brand_name(name)
    with _duplicate_name_as_conflict():
        result = (
            client.table("brands")
            .insert({"owner_user_id": user.id, "name": name})
            .execute()
        )
    row = result.data[0]
    return _brand_response(row, _kit_status(client, row["id"]))


def rename_brand(client: Client, user: User, brand_id: UUID | str, name: str) -> BrandResponse:
    name = _valid_brand_name(name)
    brand = get_owned_brand(client, user, brand_id)
    if name == brand["name"]:
        return _brand_response(brand, _kit_status(client, brand["id"]))
    with _duplicate_name_as_conflict():
        result = (
            client.table("brands")
            .update({"name": name})
            .eq("id", brand["id"])
            .execute()
        )
    row = result.data[0]
    return _brand_response(row, _kit_status(client, row["id"]))


def brand_logo_url(logo_path: str | None, updated_at: str | None = None) -> str | None:
    if logo_path is None:
        return None
    logo_url = f"{settings.SUPABASE_URL}/storage/v1/object/public/{settings.STORAGE_BUCKET}/{logo_path}"
    if updated_at:
        return f"{logo_url}?{urlencode({'v': updated_at})}"
    return logo_url


def _valid_brand_name(name: str) -> str:
    return parse_input(CreateBrandRequest, {"name": name}).name


@contextmanager
def _duplicate_name_as_conflict():
    try:
        yield
    except APIError as e:
        if "uq_brands_owner_name_ci" in str(e) or "duplicate key" in str(e):
            raise ConflictError(
                "DUPLICATE_BRAND_NAME", "You already have a Brand with this name"
            ) from e
        raise


def _kit_status(client: Client, brand_id: str) -> str:
    result = (
        client.table("brand_kits")
        .select("status")
        .eq("brand_id", brand_id)
        .maybe_single()
        .execute()
    )
    if result is None or result.data is None:
        return "not_started"
    return result.data["status"]


def _brand_response(row: dict, kit_status: str) -> BrandResponse:
    return BrandResponse(
        id=row["id"],
        name=row["name"],
        logo_url=brand_logo_url(row.get("logo_path"), row.get("updated_at")),
        kit_status=kit_status,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
