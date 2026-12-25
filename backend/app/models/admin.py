from datetime import datetime

from pydantic import BaseModel


class GenerationStatusBreakdown(BaseModel):
    pending: int
    processing: int
    succeeded: int
    failed: int


class GenerationProviderBreakdown(BaseModel):
    openai: int
    gemini: int
    openrouter: int


class GenerationKindBreakdown(BaseModel):
    image: int
    video: int


class FailureCount(BaseModel):
    """How many images and videos failed with one error code."""

    error_code: str
    images: int
    videos: int


class VideoSeconds(BaseModel):
    """How long videos took, from the request to Google until they were stored."""

    median: float
    p90: float


class AdminStatsResponse(BaseModel):
    total_accounts: int
    total_brands: int
    total_generations: int
    generations_by_status: GenerationStatusBreakdown
    generations_by_provider: GenerationProviderBreakdown
    generations_last_7d: int
    generations_last_30d: int
    brand_kits_complete: int
    active_provider_keys: int
    generations_by_kind: GenerationKindBreakdown
    video_spend_last_30d_usd: float
    failures_last_30d: list[FailureCount]
    video_seconds_last_30d: VideoSeconds | None
    gemini_keys_without_video_access: int


class AdminBrandListItem(BaseModel):
    id: str
    name: str
    owner_user_id: str
    owner_full_name: str | None
    kit_status: str
    generation_count: int
    video_count: int
    has_active_key: bool
    created_at: datetime


class AdminBrandsPage(BaseModel):
    items: list[AdminBrandListItem]
    page: int
    per_page: int
    total: int
