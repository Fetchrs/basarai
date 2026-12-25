from datetime import datetime
from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ProviderEnum(str, Enum):
    openai = "openai"
    gemini = "gemini"
    openrouter = "openrouter"


class LogoModeEnum(str, Enum):
    none = "none"
    prompt = "prompt"
    watermark = "watermark"
    both = "both"


class GenerationStatusEnum(str, Enum):
    pending = "pending"
    processing = "processing"
    succeeded = "succeeded"
    failed = "failed"


class GenerationKindEnum(str, Enum):
    image = "image"
    video = "video"


class ImagePresetEnum(str, Enum):
    instagram_post = "instagram_post"
    instagram_story = "instagram_story"
    instagram_reel_cover = "instagram_reel_cover"
    facebook_post = "facebook_post"
    facebook_cover = "facebook_cover"
    facebook_story = "facebook_story"
    twitter_post = "twitter_post"
    twitter_header = "twitter_header"
    linkedin_post = "linkedin_post"
    linkedin_banner = "linkedin_banner"
    tiktok_video_cover = "tiktok_video_cover"
    youtube_thumbnail = "youtube_thumbnail"
    youtube_banner = "youtube_banner"


class VideoPresetEnum(str, Enum):
    instagram_reel = "instagram_reel"
    instagram_story_video = "instagram_story_video"
    tiktok_video = "tiktok_video"
    youtube_short = "youtube_short"
    facebook_story_video = "facebook_story_video"
    youtube_video = "youtube_video"
    facebook_video = "facebook_video"
    linkedin_video = "linkedin_video"
    x_video = "x_video"


PlatformPreset = ImagePresetEnum | VideoPresetEnum


class Choice(BaseModel):
    """One value a Generation accepts, as `id`, with a label to show people."""

    id: str
    label: str


class PlatformPresetChoice(Choice):
    kind: GenerationKindEnum
    width: int
    height: int


class VideoLengthChoice(BaseModel):
    seconds: int
    cost_estimate_usd: float = Field(
        description="What a video this long should cost on the User's own Gemini bill."
    )


class GenerationOptions(BaseModel):
    providers: list[Choice]
    platform_presets: list[PlatformPresetChoice]
    logo_modes: list[Choice]
    video_lengths: list[VideoLengthChoice]


PROMPT_MIN_LENGTH = 3
PROMPT_MAX_LENGTH = 4000


class _PromptedRequest(BaseModel):
    prompt: str = Field(..., min_length=PROMPT_MIN_LENGTH, max_length=PROMPT_MAX_LENGTH)

    @field_validator("prompt")
    @classmethod
    def strip_prompt(cls, v: str) -> str:
        v = v.strip()
        if len(v) < PROMPT_MIN_LENGTH:
            raise ValueError(
                f"Prompt must be at least {PROMPT_MIN_LENGTH} characters after trimming"
            )
        if len(v) > PROMPT_MAX_LENGTH:
            raise ValueError(
                f"Prompt must be at most {PROMPT_MAX_LENGTH} characters after trimming"
            )
        return v


class GenerateRequest(_PromptedRequest):
    provider: ProviderEnum
    platform_preset: ImagePresetEnum
    logo_mode: LogoModeEnum = LogoModeEnum.none


VideoLengthSeconds = Literal[4, 8, 12]
DEFAULT_VIDEO_LENGTH_SECONDS: VideoLengthSeconds = 8


class GenerateVideoRequest(_PromptedRequest):
    """A video is always made by Gemini."""

    platform_preset: VideoPresetEnum
    length_seconds: VideoLengthSeconds = DEFAULT_VIDEO_LENGTH_SECONDS
    logo_mode: LogoModeEnum = LogoModeEnum.none
    start_image_generation_id: UUID | None = Field(
        default=None,
        description="A succeeded image Generation of the same Brand to use as the first frame.",
    )


class GenerationResponse(BaseModel):
    id: str
    kind: GenerationKindEnum
    prompt: str
    provider: ProviderEnum
    model: str
    platform_preset: PlatformPreset
    width: int
    height: int
    logo_mode: LogoModeEnum
    status: GenerationStatusEnum
    image_url: str | None
    video_url: str | None
    poster_url: str | None
    start_image_generation_id: str | None
    length_seconds: int | None
    cost_estimate_usd: float | None
    warnings: list[str]
    download_filename: str | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None


class GenerationHistoryItem(BaseModel):
    id: str
    kind: GenerationKindEnum
    prompt_excerpt: str
    provider: ProviderEnum
    model: str
    platform_preset: PlatformPreset
    width: int
    height: int
    logo_mode: LogoModeEnum
    status: GenerationStatusEnum
    image_url: str | None
    video_url: str | None
    poster_url: str | None
    start_image_generation_id: str | None
    length_seconds: int | None
    cost_estimate_usd: float | None
    warnings: list[str]
    download_filename: str | None
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None


class GenerationKindCounts(BaseModel):
    image: int
    video: int


class GenerationHistoryPage(BaseModel):
    items: list[GenerationHistoryItem]
    counts: GenerationKindCounts = Field(
        description="All the images and videos the filters match, whatever the kind filter."
    )
    next_cursor: str | None
    page_size: Literal[24]


class GenerationDetailResponse(BaseModel):
    id: str
    kind: GenerationKindEnum
    prompt: str
    provider: ProviderEnum
    model: str
    platform_preset: PlatformPreset
    width: int
    height: int
    logo_mode: LogoModeEnum
    status: GenerationStatusEnum
    provider_request_id: str | None
    image_url: str | None
    video_url: str | None
    poster_url: str | None
    start_image_generation_id: str | None
    length_seconds: int | None
    cost_estimate_usd: float | None
    warnings: list[str]
    download_filename: str | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None
