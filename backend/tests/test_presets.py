from datetime import UTC, datetime

import pytest

from app.services.presets import (
    MODEL_FOR_PROVIDER,
    PLATFORM_PRESETS,
    PRESET_TO_ASPECT_RATIO,
    build_download_filename,
    sanitize_brand_name,
    video_cost_estimate_usd,
)


def _presets_of_kind(kind: str) -> dict:
    return {key: preset for key, preset in PLATFORM_PRESETS.items() if preset.kind == kind}


def test_the_13_image_presets_are_unchanged():
    sizes = {key: (p.width, p.height) for key, p in _presets_of_kind("image").items()}
    assert sizes == {
        "instagram_post": (1080, 1080),
        "instagram_story": (1080, 1920),
        "instagram_reel_cover": (1080, 1920),
        "facebook_post": (1200, 630),
        "facebook_cover": (820, 312),
        "facebook_story": (1080, 1920),
        "twitter_post": (1200, 675),
        "twitter_header": (1500, 500),
        "linkedin_post": (1200, 627),
        "linkedin_banner": (1584, 396),
        "tiktok_video_cover": (1080, 1920),
        "youtube_thumbnail": (1280, 720),
        "youtube_banner": (2560, 1440),
    }


def test_the_9_video_presets_are_720p_vertical_or_landscape():
    presets = {
        p.label: (p.width, p.height, PRESET_TO_ASPECT_RATIO[key])
        for key, p in _presets_of_kind("video").items()
    }
    vertical, landscape = (720, 1280, "9:16"), (1280, 720, "16:9")
    assert presets == {
        "Instagram Reel": vertical,
        "Instagram Story": vertical,
        "TikTok Video": vertical,
        "YouTube Short": vertical,
        "Facebook Story": vertical,
        "YouTube Video": landscape,
        "Facebook Video": landscape,
        "LinkedIn Video": landscape,
        "X Video": landscape,
    }


def test_presets_dimensions_within_db_bounds():
    for key, preset in PLATFORM_PRESETS.items():
        assert 256 <= preset.width <= 4096, f"{key} width out of range"
        assert 256 <= preset.height <= 4096, f"{key} height out of range"


def test_every_preset_has_an_aspect_ratio():
    assert set(PLATFORM_PRESETS.keys()) == set(PRESET_TO_ASPECT_RATIO.keys())


def test_aspect_ratios_are_from_supported_set():
    supported = {"1:1", "9:16", "16:9"}
    for ratio in PRESET_TO_ASPECT_RATIO.values():
        assert ratio in supported


def test_model_for_provider():
    assert MODEL_FOR_PROVIDER == {
        "openai": "gpt-image-2.6-sunburst",
        "gemini": "gemini-3-pro-image",
        "openrouter": "bytedance-seed/seedream-5-5",
    }


@pytest.mark.parametrize(("seconds", "usd"), [(4, 0.28), (8, 0.56), (12, 0.83)])
def test_video_cost_estimate_per_length(seconds, usd):
    assert video_cost_estimate_usd(seconds) == usd


def test_sanitize_brand_name_simple():
    assert sanitize_brand_name("My Brand!") == "my-brand"


def test_sanitize_brand_name_keeps_arabic_letters():
    assert sanitize_brand_name("بصر") == "بصر"


def test_sanitize_brand_name_arabic_words_joined_by_hyphen():
    assert sanitize_brand_name("قهوة الصباح!") == "قهوة-الصباح"


def test_sanitize_brand_name_keeps_arabic_diacritics():
    assert sanitize_brand_name("مَقْهَى") == "مَقْهَى"


def test_sanitize_brand_name_mixed_arabic_and_latin():
    assert sanitize_brand_name("Basar بصر 2026") == "basar-بصر-2026"


def test_sanitize_brand_name_keeps_other_scripts():
    assert sanitize_brand_name("日本語") == "日本語"


def test_sanitize_brand_name_truncates_arabic_at_40_without_trailing_hyphen():
    result = sanitize_brand_name("شركة " * 20)
    assert len(result) <= 40
    assert not result.endswith("-")
    assert result.startswith("شركة-شركة")


def test_sanitize_brand_name_only_punctuation_fallback():
    assert sanitize_brand_name("!!!---...") == "brand"


def test_sanitize_brand_name_truncation_at_40():
    raw = "A very long brand name with many many many words to test truncation"
    result = sanitize_brand_name(raw)
    assert len(result) <= 40
    assert not result.endswith("-")


def test_sanitize_brand_name_collapses_hyphens():
    assert sanitize_brand_name("foo  !! bar") == "foo-bar"


def test_build_download_filename_example_from_spec():
    dt = datetime(2026, 4, 11, 14, 30, 52, tzinfo=UTC)
    result = build_download_filename("My Brand!", "instagram_post", dt)
    assert result == "my-brand-instagram_post-20260411-143052.png"


def test_build_download_filename_arabic_brand():
    dt = datetime(2026, 4, 11, 14, 30, 52, tzinfo=UTC)
    result = build_download_filename("قهوة الصباح", "instagram_post", dt)
    assert result == "قهوة-الصباح-instagram_post-20260411-143052.png"


def test_build_download_filename_of_a_video_is_an_mp4():
    dt = datetime(2026, 4, 11, 14, 30, 52, tzinfo=UTC)
    result = build_download_filename("My Brand!", "instagram_reel", dt)
    assert result == "my-brand-instagram_reel-20260411-143052.mp4"


def test_build_download_filename_converts_to_utc():
    from datetime import timedelta
    from datetime import timezone as tz
    eastern = tz(timedelta(hours=-4))
    dt = datetime(2026, 4, 11, 10, 30, 52, tzinfo=eastern)
    result = build_download_filename("My Brand!", "instagram_post", dt)
    assert result == "my-brand-instagram_post-20260411-143052.png"
