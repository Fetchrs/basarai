import re
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class BrandContext:
    name: str
    tagline: str | None = None
    tone: str | None = None
    audience: str | None = None
    colors: list[str] = field(default_factory=list)
    avoid_words: str | None = None


@dataclass(frozen=True, slots=True)
class PlatformContext:
    label: str
    width: int
    height: int
    aspect_ratio: str
    note: str


TONE_STYLE_MAP: dict[str, str] = {
    "formal": (
        "Clean, sophisticated, and authoritative. "
        "Use structured layouts and restrained color usage."
    ),
    "casual": (
        "Relaxed and approachable. "
        "Favor organic shapes and warm, inviting compositions."
    ),
    "playful": (
        "Fun, energetic, and vibrant. "
        "Bold colors, dynamic layouts, and expressive elements are encouraged."
    ),
    "professional": (
        "Polished and trustworthy. "
        "Balanced layouts with clear visual hierarchy."
    ),
    "friendly": (
        "Warm, welcoming, and inclusive. "
        "Soft edges, open compositions, and accessible imagery."
    ),
}

# How each tone moves and sounds in a video; TONE_STYLE_MAP says how it looks.
TONE_MOTION_MAP: dict[str, str] = {
    "formal": (
        "steady, slow camera moves; calm pacing; "
        "understated ambient or orchestral sound."
    ),
    "casual": (
        "light handheld camera; easy pacing; "
        "laid-back acoustic music and everyday ambience."
    ),
    "playful": (
        "energetic camera moves; lively pacing; "
        "upbeat music and bright sound effects."
    ),
    "professional": (
        "smooth, controlled camera moves; measured pacing; "
        "modern, unobtrusive music."
    ),
    "friendly": (
        "gentle camera moves that stay close to the subject; relaxed pacing; "
        "warm, cheerful music."
    ),
}

# The names a video prompt can call a Brand color, each with the hex it stands for.
# The hexes are tuned so that common brand colors land on the name a person would use.
COLOR_NAMES: dict[str, str] = {
    "black": "#000000",
    "charcoal gray": "#35383D",
    "slate gray": "#64748B",
    "gray": "#8A8A8A",
    "light gray": "#D3D3D3",
    "white": "#FFFFFF",
    "cream": "#FFF8DC",
    "beige": "#D9BC92",
    "brown": "#8B5A2B",
    "dark brown": "#4A2C17",
    "burgundy": "#7B1230",
    "bright red": "#DC2626",
    "coral": "#FF7F61",
    "bright orange": "#F97316",
    "golden yellow": "#F5B014",
    "bright yellow": "#FFEB1F",
    "pale yellow": "#FEF3A8",
    "olive green": "#6B7A2A",
    "lime green": "#84D61C",
    "bright green": "#22B550",
    "emerald green": "#10B070",
    "dark green": "#14532D",
    "mint green": "#A9EBCB",
    "teal": "#0F8A85",
    "turquoise": "#22CFC4",
    "sky blue": "#45B4F2",
    "light blue": "#CFE4FC",
    "bright blue": "#2563EB",
    "navy blue": "#172A5E",
    "violet": "#7C3AED",
    "dark purple": "#4C1D7A",
    "lavender": "#DCD2F9",
    "magenta": "#D01FC0",
    "hot pink": "#F0408F",
    "light pink": "#FBC4D8",
}

# A hex color as people type it. The short forms are also how a hashtag can look, such as
# #cafe or #365, so they count only with both letters and digits, or one repeated character.
_TYPED_HEX = re.compile(
    r"#("
    r"[0-9a-f]{6}(?:[0-9a-f]{2})?"
    r"|(?=[a-f]*[0-9])(?=[0-9]*[a-f])[0-9a-f]{3,4}"
    r"|([0-9a-f])\2{2,3}"
    r")\b",
    re.IGNORECASE,
)

PLATFORM_NOTES: dict[str, str] = {
    "instagram_post": (
        "Square 1:1 format. Design should work as a grid tile "
        "— keep key content centered."
    ),
    "instagram_story": (
        "Full-screen vertical format. Place key content in the safe middle 60% "
        "to avoid UI overlaps at top and bottom."
    ),
    "instagram_reel_cover": (
        "Full-screen vertical format. Place key content in the safe middle 60% "
        "to avoid UI overlaps at top and bottom."
    ),
    "facebook_post": (
        "Landscape format. Ensure text and focal elements "
        "are clear at small preview sizes."
    ),
    "facebook_cover": (
        "Ultra-wide banner. Design for horizontal scanning "
        "— no critical content at the extreme edges (may be cropped on mobile)."
    ),
    "facebook_story": (
        "Full-screen vertical format. Place key content in the safe middle 60% "
        "to avoid UI overlaps at top and bottom."
    ),
    "twitter_post": (
        "Landscape format. Ensure text and focal elements "
        "are clear at small preview sizes."
    ),
    "twitter_header": (
        "Ultra-wide banner. Design for horizontal scanning "
        "— no critical content at the extreme edges (may be cropped on mobile)."
    ),
    "linkedin_post": (
        "Landscape format. Ensure text and focal elements "
        "are clear at small preview sizes."
    ),
    "linkedin_banner": (
        "Ultra-wide banner. Design for horizontal scanning "
        "— no critical content at the extreme edges (may be cropped on mobile)."
    ),
    "tiktok_video_cover": (
        "Full-screen vertical format. Place key content in the safe middle 60% "
        "to avoid UI overlaps at top and bottom."
    ),
    "youtube_thumbnail": (
        "Landscape format. Ensure text and focal elements "
        "are clear at small preview sizes."
    ),
    "youtube_banner": (
        "Ultra-wide banner. Design for horizontal scanning "
        "— no critical content at the extreme edges (may be cropped on mobile)."
    ),
}

# Without a Start Image, a video's composition depends only on its shape, by aspect ratio.
VIDEO_SHAPE_NOTES: dict[str, str] = {
    "9:16": (
        "Full-screen vertical. Keep the subject in the middle, away from the top "
        "and bottom, where the app's buttons sit."
    ),
    "16:9": (
        "Landscape. Keep the subject large and clear, since it is often watched small."
    ),
}

START_IMAGE_NOTE = (
    "Animate the provided first frame. Keep everything in it unchanged, "
    "including any text and the logo."
)


def build_platform_context(
    preset_id: str, width: int, height: int, aspect_ratio: str
) -> PlatformContext:
    from app.services.presets import PLATFORM_PRESETS

    return PlatformContext(
        label=PLATFORM_PRESETS[preset_id].label,
        width=width,
        height=height,
        aspect_ratio=aspect_ratio,
        note=PLATFORM_NOTES[preset_id],
    )


def _color_name(hex_code: str) -> str:
    """The COLOR_NAMES entry nearest to a `#RRGGBB` color."""

    def distance(name: str) -> int:
        pairs = zip(_rgb(hex_code), _rgb(COLOR_NAMES[name]), strict=True)
        return sum((a - b) ** 2 for a, b in pairs)

    return min(COLOR_NAMES, key=distance)


def _with_color_names(text: str) -> str:
    """`text` with each hex color someone typed in it called by its name instead."""

    def name(match: re.Match[str]) -> str:
        digits = match[1]
        if len(digits) < 6:
            digits = "".join(digit * 2 for digit in digits)
        # Any digits after the sixth say how clear the color is.
        return _color_name(f"#{digits[:6]}")

    return _TYPED_HEX.sub(name, text)


def _rgb(hex_code: str) -> bytes:
    return bytes.fromhex(hex_code.removeprefix("#"))


def _video_logo_note(logo_attached: bool, with_start_image: bool) -> str:
    where = "clearly at least once, for example on a sign, a package or the final frame"
    if not logo_attached:
        return f"Show the brand's logo {where}."
    # Two images can mean a first and a last frame, so the prompt says what each one is.
    which = (
        "The first image is the first frame. The second image is only a reference for "
        "the brand's logo, not a frame."
        if with_start_image
        else "The extra image is the brand's logo."
    )
    return f"{which} Show it {where}, without changing its shape or colors."


def compose_video_prompt(
    *,
    user_prompt: str,
    brand_context: BrandContext | None,
    aspect_ratio: str,
    with_logo: bool = False,
    logo_attached: bool = True,
    with_start_image: bool = False,
) -> str:
    """The prompt for one video: the image prompt's layers, written for motion and sound.

    `with_logo` asks for the Logo, which the request carries as an image unless
    `logo_attached` is False. `with_start_image` is for a request that carries the first
    frame, always ahead of the Logo. That frame already has a look, so the prompt leaves
    out the Brand's style and colors.

    The Brand's colors go in as names, also where the Brand Kit's own words hold a hex:
    Omni once painted a hex code onto the scene as text.
    """
    sections: list[str] = []

    # Layer 1: System role, and the rules every video keeps
    sections.append(
        "You are a professional social media video director. "
        "Create a high-quality video following these specifications. "
        "The bracketed section headers (lines wrapped in === ===) are "
        "instructions for you only — never reproduce them, the section "
        "names, or any of this metadata as visible text inside the video.\n"
        "Film it as one continuous shot, no cuts.\n"
        "Sound is music and ambience that fit the scene. "
        "No one speaks unless the request asks for speech; then use the "
        "language it asks for, or else the language it is written in.\n"
        "Don't put any words on screen unless the request asks for them, "
        "and spell them exactly."
    )

    # Layer 2: Brand identity (only non-null fields)
    if brand_context is not None:
        lines: list[str] = [f"Brand: {brand_context.name}"]
        if brand_context.tagline:
            tagline = _with_color_names(brand_context.tagline)
            lines.append(f'Tagline, as context only: "{tagline}"')
        if brand_context.tone in TONE_STYLE_MAP and not with_start_image:
            lines.append(f"Visual style: {TONE_STYLE_MAP[brand_context.tone]}")
        if brand_context.tone in TONE_MOTION_MAP:
            lines.append(
                "Motion and sound, unless the request says otherwise: "
                f"{TONE_MOTION_MAP[brand_context.tone]}"
            )
        if brand_context.audience:
            lines.append(
                f"Target audience: {_with_color_names(brand_context.audience)} "
                "— the video should resonate with this demographic."
            )
        if brand_context.colors and not with_start_image:
            names = dict.fromkeys(_color_name(color) for color in brand_context.colors)
            lines.append(
                f"Brand colors: {', '.join(names)} "
                "— incorporate these as the dominant palette."
            )
        if brand_context.avoid_words:
            lines.append(
                "AVOID the following in everything seen, written or spoken: "
                f"{_with_color_names(brand_context.avoid_words)}"
            )
        sections.append("=== BRAND IDENTITY ===\n" + "\n".join(lines))

    # Layer 3: Composition guidance (always present)
    composition = START_IMAGE_NOTE if with_start_image else VIDEO_SHAPE_NOTES[aspect_ratio]
    sections.append(f"=== COMPOSITION ===\n{composition}")

    # Layer 4: Logo (conditional)
    if with_logo:
        sections.append(
            f"=== LOGO ===\n{_video_logo_note(logo_attached, with_start_image)}"
        )

    # Layer 5: User request (always last)
    sections.append(f"=== VIDEO REQUEST ===\n{user_prompt}")

    return "\n\n".join(sections)


def compose_full_prompt(
    *,
    user_prompt: str,
    brand_context: BrandContext | None,
    platform: PlatformContext,
    logo_mode: str,
    brand_has_logo: bool,
) -> str:
    sections: list[str] = []

    # Layer 1: System role
    sections.append(
        "You are a professional social media image designer. "
        "Create a high-quality image following these specifications. "
        "The bracketed section headers (lines wrapped in === ===) are "
        "instructions for you only — never reproduce them, the section "
        "names, or any of this metadata as visible text inside the image."
    )

    # Layer 2: Brand identity (only non-null fields)
    if brand_context is not None:
        lines: list[str] = [f"Brand: {brand_context.name}"]
        if brand_context.tagline:
            lines.append(f'Tagline: "{brand_context.tagline}"')
        if brand_context.tone and brand_context.tone in TONE_STYLE_MAP:
            lines.append(f"Visual style: {TONE_STYLE_MAP[brand_context.tone]}")
        if brand_context.audience:
            lines.append(
                f"Target audience: {brand_context.audience} "
                "— design should resonate with this demographic."
            )
        if brand_context.colors:
            lines.append(
                f"Brand colors: {', '.join(brand_context.colors)} "
                "— incorporate these as the dominant palette."
            )
        if brand_context.avoid_words:
            lines.append(
                "AVOID the following in all visual and textual elements: "
                f"{brand_context.avoid_words}"
            )
        sections.append("=== BRAND IDENTITY ===\n" + "\n".join(lines))

    # Layer 3: Composition guidance (always present).
    # NOTE: Platform name and dimensions are intentionally omitted from the
    # prompt body — Gemini was rendering them as on-canvas headers/subtitles.
    # Aspect ratio is already passed via the provider's ImageConfig.
    sections.append(
        "=== COMPOSITION ===\n"
        f"{platform.note}"
    )

    # Layer 4: Logo (conditional)
    if logo_mode in ("prompt", "both") and brand_has_logo:
        sections.append(
            "=== LOGO ===\n"
            "Include the brand logo in the design — place it in a corner or "
            "integrate it naturally into the composition. "
            "Ensure it is clearly visible but does not dominate the scene."
        )

    # Layer 5: User request (always last)
    sections.append(f"=== IMAGE REQUEST ===\n{user_prompt}")

    return "\n\n".join(sections)