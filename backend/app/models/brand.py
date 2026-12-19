from datetime import datetime
from typing import Optional

from pydantic import BaseModel, field_validator


BRAND_NAME_MIN_LENGTH = 2
BRAND_NAME_MAX_LENGTH = 120


def _validate_brand_name(v: str) -> str:
    v = v.strip()
    if len(v) < BRAND_NAME_MIN_LENGTH or len(v) > BRAND_NAME_MAX_LENGTH:
        raise ValueError(
            f"Brand name must be between {BRAND_NAME_MIN_LENGTH} and "
            f"{BRAND_NAME_MAX_LENGTH} characters"
        )
    return v


class CreateBrandRequest(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return _validate_brand_name(v)


class UpdateBrandRequest(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return _validate_brand_name(v)


class BrandResponse(BaseModel):
    id: str
    name: str
    logo_url: Optional[str] = None
    kit_status: str = "not_started"
    created_at: datetime
    updated_at: datetime


class BrandListItem(BaseModel):
    id: str
    name: str
    logo_url: Optional[str] = None
    kit_status: str = "not_started"
    created_at: datetime


class DeleteBrandRequest(BaseModel):
    confirm_name: str


class LogoUploadResponse(BaseModel):
    logo_url: str
