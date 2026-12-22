import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone

from app.models.generation import (
    Choice,
    GenerationKindEnum,
    GenerationOptions,
    LogoModeEnum,
    PlatformPresetChoice,
    ProviderEnum,
    VideoLengthChoice,
)


@dataclass(frozen=True, slots=True)
class PlatformPreset:
    """A target placement. `aspect_ratio` is the shape asked of the Provider, which
    can differ from the exact width and height."""

    kind: GenerationKindEnum
    width: int
    height: int
    aspect_ratio: str
    label: str


_IMAGE = GenerationKindEnum.image
_VIDEO = GenerationKindEnum.video

PLATFORM_PRESETS: dict[str, PlatformPreset] = {
    "instagram_post":        PlatformPreset(_IMAGE, 1080, 1080, "1:1",  "Instagram Post"),
    "instagram_story":       PlatformPreset(_IMAGE, 1080, 1920, "9:16", "Instagram Story"),
    "instagram_reel_cover":  PlatformPreset(_IMAGE, 1080, 1920, "9:16", "Instagram Reel Cover"),
    "facebook_post":         PlatformPreset(_IMAGE, 1200,  630, "16:9", "Facebook Post"),
    "facebook_cover":        PlatformPreset(_IMAGE,  820,  312, "16:9", "Facebook Cover"),
    "facebook_story":        PlatformPreset(_IMAGE, 1080, 1920, "9:16", "Facebook Story"),
    "twitter_post":          PlatformPreset(_IMAGE, 1200,  675, "16:9", "Twitter Post"),
    "twitter_header":        PlatformPreset(_IMAGE, 1500,  500, "16:9", "Twitter Header"),
    "linkedin_post":         PlatformPreset(_IMAGE, 1200,  627, "16:9", "LinkedIn Post"),
    "linkedin_banner":       PlatformPreset(_IMAGE, 1584,  396, "16:9", "LinkedIn Banner"),
    "tiktok_video_cover":    PlatformPreset(_IMAGE, 1080, 1920, "9:16", "TikTok Video Cover"),
    "youtube_thumbnail":     PlatformPreset(_IMAGE, 1280,  720, "16:9", "YouTube Thumbnail"),
    "youtube_banner":        PlatformPreset(_IMAGE, 2560, 1440, "16:9", "YouTube Banner"),
    "instagram_reel":        PlatformPreset(_VIDEO,  720, 1280, "9:16", "Instagram Reel"),
    "instagram_story_video": PlatformPreset(_VIDEO,  720, 1280, "9:16", "Instagram Story"),
    "tiktok_video":          PlatformPreset(_VIDEO,  720, 1280, "9:16", "TikTok Video"),
    "youtube_short":         PlatformPreset(_VIDEO,  720, 1280, "9:16", "YouTube Short"),
    "facebook_story_video":  PlatformPreset(_VIDEO,  720, 1280, "9:16", "Facebook Story"),
    "youtube_video":         PlatformPreset(_VIDEO, 1280,  720, "16:9", "YouTube Video"),
    "facebook_video":        PlatformPreset(_VIDEO, 1280,  720, "16:9", "Facebook Video"),
    "linkedin_video":        PlatformPreset(_VIDEO, 1280,  720, "16:9", "LinkedIn Video"),
    "x_video":               PlatformPreset(_VIDEO, 1280,  720, "16:9", "X Video"),
}

MODEL_FOR_PROVIDER: dict[str, str] = {
    "openai": "gpt-image-2",
    "gemini": "gemini-3-pro-image-preview",
}

# Change these two together. The price is for 720p: 5,792 output tokens per second
# at $12 per million.
VIDEO_MODEL = "gemini-omni-1.2-flash"
VIDEO_PRICE_PER_SECOND_USD = 0.069504

VIDEO_LENGTHS_SECONDS = (4, 8, 12)

_PROVIDER_LABELS = {ProviderEnum.openai: "OpenAI", ProviderEnum.gemini: "Gemini"}
_LOGO_MODE_LABELS = {
    LogoModeEnum.none: "Leave the Logo out",
    LogoModeEnum.prompt: "Describe the Logo in the prompt",
    LogoModeEnum.watermark: "Stamp the Logo on as a watermark",
    LogoModeEnum.both: "Describe the Logo in the prompt and stamp it on",
}


def video_cost_estimate_usd(length_seconds: int) -> float:
    """The Cost Estimate of a video of this length, to the cent."""
    return round(length_seconds * VIDEO_PRICE_PER_SECOND_USD, 2)


def generation_options() -> GenerationOptions:
    """Every value a Generation can be made with; the same for every Brand."""
    return GenerationOptions(
        providers=[Choice(id=p.value, label=_PROVIDER_LABELS[p]) for p in ProviderEnum],
        platform_presets=[
            PlatformPresetChoice(
                id=preset_id,
                label=preset.label,
                kind=preset.kind,
                width=preset.width,
                height=preset.height,
            )
            for preset_id, preset in PLATFORM_PRESETS.items()
        ],
        logo_modes=[Choice(id=m.value, label=_LOGO_MODE_LABELS[m]) for m in LogoModeEnum],
        video_lengths=[
            VideoLengthChoice(seconds=seconds, cost_estimate_usd=video_cost_estimate_usd(seconds))
            for seconds in VIDEO_LENGTHS_SECONDS
        ],
    )


_HYPHEN_RUNS = re.compile(r"-+")


def _is_name_char(char: str) -> bool:
    # Letters and digits in any script, plus combining marks such as Arabic harakat.
    return char.isalnum() or unicodedata.category(char).startswith("M")


def sanitize_brand_name(raw: str) -> str:
    normalized = unicodedata.normalize("NFC", raw).lower()
    replaced = "".join(c if _is_name_char(c) else "-" for c in normalized)
    cleaned = _HYPHEN_RUNS.sub("-", replaced).strip("-")
    if not cleaned:
        return "brand"
    truncated = cleaned[:40].rstrip("-")
    return truncated or "brand"


def build_download_filename(
    brand_name: str, preset_identifier: str, completed_at: datetime
) -> str:
    ts = completed_at.astimezone(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"{sanitize_brand_name(brand_name)}-{preset_identifier}-{ts}.png"
