import pytest

from app.models.kit import ToneEnum
from app.services.presets import PLATFORM_PRESETS, PRESET_TO_ASPECT_RATIO
from app.services.prompt_composer import (
    PLATFORM_NOTES,
    TONE_STYLE_MAP,
    BrandContext,
    PlatformContext,
    compose_full_prompt,
    compose_video_prompt,
)

USER_PROMPT = "A modern minimal office"

SAMPLE_BRAND = BrandContext(
    name="Acme",
    tagline="Build the future",
    tone="professional",
    audience="startup founders aged 25-40",
    colors=["#1E3A8A", "#3B82F6"],
    avoid_words="cheap, discount, budget",
)

SAMPLE_PLATFORM = PlatformContext(
    label="Instagram Post",
    width=1080,
    height=1080,
    aspect_ratio="1:1",
    note="Square 1:1 format. Design should work as a grid tile — keep key content centered.",
)


# --- Section ordering ---


def test_system_role_is_first():
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=None,
        platform=SAMPLE_PLATFORM,
        logo_mode="none",
        brand_has_logo=False,
    )
    assert result.startswith("You are a professional social media image designer.")


def test_section_ordering_full():
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=SAMPLE_BRAND,
        platform=SAMPLE_PLATFORM,
        logo_mode="prompt",
        brand_has_logo=True,
    )
    brand_idx = result.index("=== BRAND IDENTITY ===")
    composition_idx = result.index("=== COMPOSITION ===")
    logo_idx = result.index("=== LOGO ===")
    request_idx = result.index("=== IMAGE REQUEST ===")
    assert brand_idx < composition_idx < logo_idx < request_idx


def test_user_request_is_last():
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=SAMPLE_BRAND,
        platform=SAMPLE_PLATFORM,
        logo_mode="none",
        brand_has_logo=False,
    )
    assert result.endswith(f"=== IMAGE REQUEST ===\n{USER_PROMPT}")


# --- Brand context ---


def test_no_brand_context_omits_brand_section():
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=None,
        platform=SAMPLE_PLATFORM,
        logo_mode="none",
        brand_has_logo=False,
    )
    assert "BRAND IDENTITY" not in result


def test_full_brand_context_includes_all_fields():
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=SAMPLE_BRAND,
        platform=SAMPLE_PLATFORM,
        logo_mode="none",
        brand_has_logo=False,
    )
    assert "Brand: Acme" in result
    assert 'Tagline: "Build the future"' in result
    assert "Visual style:" in result
    assert "Target audience: startup founders aged 25-40" in result
    assert "Brand colors: #1E3A8A, #3B82F6" in result
    assert "AVOID" in result
    assert "cheap, discount, budget" in result


def test_partial_brand_context_omits_null_fields():
    partial = BrandContext(name="MiniBrand", tone="casual", audience="teens", colors=["#FF0000"])
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=partial,
        platform=SAMPLE_PLATFORM,
        logo_mode="none",
        brand_has_logo=False,
    )
    assert "Brand: MiniBrand" in result
    assert "Tagline" not in result
    assert "AVOID" not in result
    assert "Visual style:" in result
    assert "Target audience: teens" in result


def test_no_none_specified_in_output():
    partial = BrandContext(name="TestBrand")
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=partial,
        platform=SAMPLE_PLATFORM,
        logo_mode="none",
        brand_has_logo=False,
    )
    assert "None specified" not in result
    assert "None" not in result.split("=== BRAND IDENTITY ===")[1].split("=== PLATFORM ===")[0]


# --- Tone mapping ---


def test_each_tone_maps_to_style():
    for tone, expected_style in TONE_STYLE_MAP.items():
        ctx = BrandContext(name="T", tone=tone, audience="x", colors=["#000"])
        result = compose_full_prompt(
            user_prompt=USER_PROMPT,
            brand_context=ctx,
            platform=SAMPLE_PLATFORM,
            logo_mode="none",
            brand_has_logo=False,
        )
        assert expected_style in result, f"tone={tone} style not found"


# --- Platform context ---


def test_platform_always_present():
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=None,
        platform=SAMPLE_PLATFORM,
        logo_mode="none",
        brand_has_logo=False,
    )
    assert "=== COMPOSITION ===" in result
    assert "grid tile" in result


def test_platform_label_and_dimensions_not_leaked_to_prompt():
    # Prevents Gemini from rendering platform metadata as on-canvas text.
    # See: regression where "Facebook Post" + "1200x630 landscape" appeared
    # as a header/subtitle on generated images.
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=None,
        platform=SAMPLE_PLATFORM,
        logo_mode="none",
        brand_has_logo=False,
    )
    assert "Instagram Post" not in result
    assert "1080x1080" not in result
    assert "Platform:" not in result


def test_platform_notes_cover_all_image_presets():
    image_presets = [key for key, preset in PLATFORM_PRESETS.items() if preset.kind == "image"]
    for preset_id in image_presets:
        assert preset_id in PLATFORM_NOTES, f"Missing PLATFORM_NOTES entry for {preset_id}"


# --- Logo mode ---


def test_logo_prompt_mode_with_logo():
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=None,
        platform=SAMPLE_PLATFORM,
        logo_mode="prompt",
        brand_has_logo=True,
    )
    assert "=== LOGO ===" in result
    assert "corner" in result


def test_logo_prompt_mode_without_logo():
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=None,
        platform=SAMPLE_PLATFORM,
        logo_mode="prompt",
        brand_has_logo=False,
    )
    assert "LOGO" not in result


def test_logo_watermark_mode_never_in_prompt():
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=None,
        platform=SAMPLE_PLATFORM,
        logo_mode="watermark",
        brand_has_logo=True,
    )
    assert "LOGO" not in result


def test_logo_both_mode_with_logo():
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=None,
        platform=SAMPLE_PLATFORM,
        logo_mode="both",
        brand_has_logo=True,
    )
    assert "=== LOGO ===" in result


def test_logo_both_mode_without_logo():
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=None,
        platform=SAMPLE_PLATFORM,
        logo_mode="both",
        brand_has_logo=False,
    )
    assert "LOGO" not in result


def test_logo_none_mode():
    result = compose_full_prompt(
        user_prompt=USER_PROMPT,
        brand_context=None,
        platform=SAMPLE_PLATFORM,
        logo_mode="none",
        brand_has_logo=True,
    )
    assert "LOGO" not in result


# --- Video prompts ---


def _video_prompt(
    brand_context=None,
    aspect_ratio="9:16",
    user_prompt=USER_PROMPT,
    with_logo=False,
    with_start_image=False,
    logo_attached=True,
) -> str:
    return compose_video_prompt(
        user_prompt=user_prompt,
        brand_context=brand_context,
        aspect_ratio=aspect_ratio,
        with_start_image=with_start_image,
        logo_attached=logo_attached,
        with_logo=with_logo,
    )


def test_a_video_prompt_goes_from_role_to_brand_to_composition_to_the_request():
    result = _video_prompt(SAMPLE_BRAND)

    assert result.startswith("You are a professional social media video director.")
    assert (
        result.index("=== BRAND IDENTITY ===")
        < result.index("=== COMPOSITION ===")
        < result.index("=== VIDEO REQUEST ===")
    )
    assert result.endswith(f"=== VIDEO REQUEST ===\n{USER_PROMPT}")


@pytest.mark.parametrize("brand_context", [None, SAMPLE_BRAND], ids=["no kit", "full kit"])
@pytest.mark.parametrize(
    "rule",
    [
        "one continuous shot, no cuts",
        "never reproduce them",
        "No one speaks unless the request asks for speech",
        "Don't put any words on screen unless the request asks for them, and spell them exactly.",
    ],
    ids=["one shot", "section headers", "no speech", "no words"],
)
def test_every_video_prompt_keeps_the_rules_for_all_clips(rule, brand_context):
    assert rule in _video_prompt(brand_context)


def test_a_video_prompt_without_a_brand_kit_has_no_brand_section():
    assert "BRAND IDENTITY" not in _video_prompt(None)


@pytest.mark.parametrize(
    ("aspect_ratio", "note"),
    [
        (
            "9:16",
            (
                "Full-screen vertical. Keep the subject in the middle, away from the top "
                "and bottom, where the app's buttons sit."
            ),
        ),
        (
            "16:9",
            "Landscape. Keep the subject large and clear, since it is often watched small.",
        ),
    ],
    ids=["vertical", "landscape"],
)
def test_a_video_prompt_has_the_composition_note_of_its_shape_only(aspect_ratio, note):
    result = _video_prompt(aspect_ratio=aspect_ratio)

    composition = result.split("=== COMPOSITION ===\n")[1].split("\n\n===")[0]
    assert composition == note


def test_every_video_preset_has_a_composition_note():
    video_presets = [key for key, preset in PLATFORM_PRESETS.items() if preset.kind == "video"]
    for preset_id in video_presets:
        assert "=== COMPOSITION ===" in _video_prompt(
            aspect_ratio=PRESET_TO_ASPECT_RATIO[preset_id]
        )


@pytest.mark.parametrize(
    ("tone", "motion_and_sound"),
    [
        ("formal", ["steady, slow camera", "calm pacing", "ambient or orchestral"]),
        ("casual", ["handheld camera", "easy pacing", "acoustic"]),
        ("playful", ["energetic camera", "lively pacing", "upbeat"]),
        ("professional", ["smooth, controlled camera", "measured pacing", "modern"]),
        ("friendly", ["gentle camera", "relaxed pacing", "warm"]),
    ],
)
def test_each_tone_sets_a_videos_default_motion_and_sound(tone, motion_and_sound):
    result = _video_prompt(BrandContext(name="Acme", tone=tone))

    [line] = [li for li in result.splitlines() if li.startswith("Motion and sound")]
    assert "unless the request says otherwise" in line
    for words in motion_and_sound:
        assert words in line


def test_every_brand_kit_tone_has_a_video_line():
    for tone in ToneEnum:
        assert "Motion and sound" in _video_prompt(BrandContext(name="Acme", tone=tone.value))


def test_a_video_prompt_describes_the_brand_from_its_kit():
    result = _video_prompt(SAMPLE_BRAND)

    assert "Brand: Acme" in result
    assert 'Tagline, as context only: "Build the future"' in result
    assert "Visual style: Polished and trustworthy." in result
    assert "Target audience: startup founders aged 25-40" in result
    assert "AVOID" in result
    assert "cheap, discount, budget" in result


def test_a_video_prompt_leaves_out_unanswered_kit_questions():
    result = _video_prompt(BrandContext(name="Acme"))

    brand_section = result.split("=== BRAND IDENTITY ===\n")[1].split("\n\n===")[0]
    assert brand_section == "Brand: Acme"


@pytest.mark.parametrize(
    ("hex_code", "name"),
    [
        ("#2563EB", "bright blue"),
        ("#1E3A8A", "navy blue"),
        ("#000000", "black"),
        ("#FFFFFF", "white"),
        ("#FF0000", "bright red"),
        ("#FF7F50", "coral"),
        ("#D4AF37", "golden yellow"),
        ("#333333", "charcoal gray"),
        ("#004225", "dark green"),
        ("#ffc0cb", "light pink"),
    ],
)
def test_a_video_prompt_names_a_brand_color_instead_of_its_hex(hex_code, name):
    result = _video_prompt(BrandContext(name="Acme", colors=[hex_code]))

    assert f"Brand colors: {name} — incorporate these as the dominant palette." in result
    assert hex_code.lstrip("#").lower() not in result.lower()


@pytest.mark.parametrize("field", ["tagline", "audience", "avoid_words"])
@pytest.mark.parametrize(
    ("typed", "named"),
    [
        ("Everything in #2563EB, always", "Everything in bright blue, always"),
        ("#ffffff and #1e3a8a.", "white and navy blue."),
        ("half-clear #2563EB80", "half-clear bright blue"),
        ("short #26e or #000", "short bright blue or black"),
        ("short and half-clear #26E8", "short and half-clear bright blue"),
    ],
)
def test_a_hex_typed_in_the_brand_kits_words_is_named_in_a_video_prompt(field, typed, named):
    result = _video_prompt(BrandContext(name="Acme", **{field: typed}))

    assert named in result
    assert "#" not in result


@pytest.mark.parametrize("words", ["Open 365 days, #365", "Meet at the #cafe", "#1 in town, #abcdefg"])
def test_a_hashtag_in_the_brand_kits_words_is_left_alone(words):
    assert words in _video_prompt(BrandContext(name="Acme", tagline=words))


def test_a_hex_in_the_users_request_is_left_as_typed():
    result = _video_prompt(BrandContext(name="Acme"), user_prompt="A wall painted #2563EB")

    assert "A wall painted #2563EB" in result


def test_brand_colors_with_the_same_name_are_named_once_in_order():
    context = BrandContext(name="Acme", colors=["#FFFFFF", "#2563EB", "#1D4ED8"])

    assert "Brand colors: white, bright blue —" in _video_prompt(context)


@pytest.mark.parametrize("aspect_ratio", ["9:16", "16:9"])
def test_a_video_from_a_start_image_is_composed_by_that_image_not_by_its_shape(aspect_ratio):
    result = _video_prompt(SAMPLE_BRAND, aspect_ratio=aspect_ratio, with_start_image=True)

    composition = result.split("=== COMPOSITION ===\n")[1].split("\n\n===")[0]
    assert composition == (
        "Animate the provided first frame. Keep everything in it unchanged, "
        "including any text and the logo."
    )
    assert result.endswith(f"=== VIDEO REQUEST ===\n{USER_PROMPT}")


def test_a_start_image_replaces_the_brands_look_and_keeps_the_rest_of_its_kit():
    result = _video_prompt(SAMPLE_BRAND, with_start_image=True)

    assert "Visual style" not in result
    assert "Brand colors" not in result
    assert "navy blue" not in result
    assert "Motion and sound, unless the request says otherwise: smooth, controlled" in result
    assert "Target audience: startup founders aged 25-40" in result
    assert "cheap, discount, budget" in result


def test_a_video_prompt_with_the_logo_asks_to_show_it_right_before_the_request():
    result = _video_prompt(SAMPLE_BRAND, with_logo=True)

    assert result.index("=== COMPOSITION ===") < result.index("=== LOGO ===")
    assert result.endswith(
        "=== LOGO ===\n"
        "The extra image is the brand's logo. Show it clearly at least once, for example "
        "on a sign, a package or the final frame, without changing its shape or colors."
        f"\n\n=== VIDEO REQUEST ===\n{USER_PROMPT}"
    )


def test_a_video_prompt_without_the_logo_never_mentions_one():
    assert "logo" not in _video_prompt(SAMPLE_BRAND).lower()


def test_with_both_images_the_prompt_says_the_logo_is_not_a_frame():
    # Google reads two images as a first and a last frame unless the prompt says otherwise.
    result = _video_prompt(SAMPLE_BRAND, with_logo=True, with_start_image=True)

    logo_section = result.split("=== LOGO ===\n")[1].split("\n\n===")[0]
    assert logo_section == (
        "The first image is the first frame. The second image is only a reference for the "
        "brand's logo, not a frame. Show it clearly at least once, for example "
        "on a sign, a package or the final frame, without changing its shape or colors."
    )


@pytest.mark.parametrize("with_start_image", [False, True])
def test_a_logo_that_is_not_attached_is_asked_for_in_words_that_name_no_image(with_start_image):
    result = _video_prompt(
        SAMPLE_BRAND, with_logo=True, logo_attached=False, with_start_image=with_start_image
    )

    logo_section = result.split("=== LOGO ===\n")[1].split("\n\n===")[0]
    assert logo_section == (
        "Show the brand's logo clearly at least once, for example "
        "on a sign, a package or the final frame."
    )
