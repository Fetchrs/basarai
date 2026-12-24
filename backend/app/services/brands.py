"""Brands: the ownership gate and the Brand rules shared by every adapter.

`get_owned_brand` is the only place that decides whether a User may touch a
Brand. Functions scoped to one Brand (Brand Kit, Generations) take the
OwnedBrand it returns.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urlencode
from uuid import UUID

from postgrest.exceptions import APIError
from supabase import Client

from app.config import settings
from app.core.auth import User
from app.core.supabase import public_url
from app.models.brand import BrandListItem, BrandResponse, CreateBrandRequest
from app.services import brand_kits
from app.services.errors import BrandNotFoundError, ConflictError, parse_input


@dataclass(frozen=True)
class OwnedBrand:
    """A Brand its User owns, as returned by get_owned_brand."""

    id: str
    owner_user_id: str
    name: str
    logo_path: str | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: dict) -> "OwnedBrand":
        return cls(
            id=row["id"],
            owner_user_id=row["owner_user_id"],
            name=row["name"],
            logo_path=row.get("logo_path"),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


def get_owned_brand(client: Client, user: User, brand_id: UUID | str) -> OwnedBrand:
    """Return the Brand if `user` owns it; otherwise raise BrandNotFoundError."""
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
    return OwnedBrand.from_row(result.data)


def get_brand(client: Client, user: User, brand_id: UUID | str) -> BrandResponse:
    return _brand_response(client, get_owned_brand(client, user, brand_id))


def list_brands(client: Client, user: User) -> list[BrandListItem]:
    result = (
        client.table("brands")
        .select("*")
        .eq("owner_user_id", user.id)
        .order("created_at", desc=True)
        .execute()
    )
    rows = result.data or []
    kit_statuses = brand_kits.kit_statuses(client, [row["id"] for row in rows])
    return [
        BrandListItem(
            id=row["id"],
            name=row["name"],
            logo_url=brand_logo_url(row.get("logo_path"), row.get("updated_at")),
            kit_status=kit_statuses[row["id"]],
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
    return _brand_response(client, OwnedBrand.from_row(result.data[0]))


def rename_brand(client: Client, user: User, brand_id: UUID | str, name: str) -> BrandResponse:
    name = _valid_brand_name(name)
    brand = get_owned_brand(client, user, brand_id)
    if name == brand.name:
        return _brand_response(client, brand)
    with _duplicate_name_as_conflict():
        result = (
            client.table("brands")
            .update({"name": name})
            .eq("id", brand.id)
            .execute()
        )
    return _brand_response(client, OwnedBrand.from_row(result.data[0]))


def brand_logo_url(logo_path: str | None, updated_at: str | None = None) -> str | None:
    if logo_path is None:
        return None
    logo_url = public_url(settings.STORAGE_BUCKET, logo_path)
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


def _brand_response(client: Client, brand: OwnedBrand) -> BrandResponse:
    return BrandResponse(
        id=brand.id,
        name=brand.name,
        logo_url=brand_logo_url(brand.logo_path, brand.updated_at),
        kit_status=brand_kits.kit_statuses(client, [brand.id])[brand.id],
        created_at=brand.created_at,
        updated_at=brand.updated_at,
    )
