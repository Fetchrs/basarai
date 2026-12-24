"""How a video uses the Brand's Logo: stamped on, shown to the model, both, or not at all."""

import io

import pytest
from PIL import Image

from app.core.auth import User
from app.services import brands, generations
from app.services.errors import LogoRequiredError
from app.services.postprocess import first_frame_jpeg
from app.services.providers.base import ProviderError
from app.services.providers.gemini_omni import (
    InlineImage,
    InputRefusedError,
    Interaction,
)
from tests.fakes import FakeBackground, FakeClock, FakeOmni, FakeSupabase, mp4, png

ALICE = User(id="user-alice", email="alice@example.com")
LOGO = png(120, 60, "lime")
DONE = Interaction("completed")
LOGO_LINE = "The extra image is the brand's logo."
REFUSED = InputRefusedError("PROVIDER_CLIENT_ERROR", "The provider rejected this request.")


@pytest.fixture
def db():
    return FakeSupabase()


@pytest.fixture
def brand(db):
    """A Brand with a Logo and a Gemini key."""
    row = db.add_brand(ALICE.id, "Acme", logo_path="brands/acme/logo.png")
    db.objects[row["logo_path"]] = LOGO
    db.add_active_key(row["id"], "gemini")
    return brands.get_owned_brand(db, ALICE, row["id"])


@pytest.fixture
def brand_without_logo(db):
    row = db.add_brand(ALICE.id, "Plain")
    db.add_active_key(row["id"], "gemini")
    return brands.get_owned_brand(db, ALICE, row["id"])


async def _start(db, brand, logo_mode: str, omni=None, background=None, clock=None) -> dict:
    return await generations.start_video_generation(
        db,
        brand,
        {
            "prompt": "A cosy café at dawn",
            "platform_preset": "instagram_reel",
            "logo_mode": logo_mode,
        },
        omni=omni or FakeOmni(),
        clock=clock or FakeClock(),
        run_in_background=background or FakeBackground(),
    )


async def _run(db, brand, logo_mode: str, omni: FakeOmni, clock=None) -> dict:
    """Start a video, run its background work, return the Generation it left."""
    background = FakeBackground()
    started = await _start(db, brand, logo_mode, omni, background, clock)
    await background.run_all()
    return generations.get_generation(db, brand, started["id"])


def _has_logo_stamp(frame: bytes) -> bool:
    """Whether a red 400 x 200 frame has the green Logo at its bottom right."""
    red, green, _blue = Image.open(io.BytesIO(frame)).convert("RGB").getpixel((350, 165))
    return green > red


@pytest.mark.asyncio
@pytest.mark.parametrize("logo_mode", ["watermark", "both"])
async def test_stamping_a_logo_the_brand_lacks_is_refused_before_anything_is_stored(
    db, brand_without_logo, logo_mode
):
    with pytest.raises(LogoRequiredError):
        await _start(db, brand_without_logo, logo_mode)

    assert db.rows("generations") == []


@pytest.mark.asyncio
@pytest.mark.parametrize("logo_mode", ["none", "prompt", "watermark", "both"])
async def test_a_started_video_keeps_its_logo_mode(db, brand, logo_mode):
    background = FakeBackground()

    row = await _start(db, brand, logo_mode, background=background)
    background.queued.pop().close()

    assert row["logo_mode"] == logo_mode


@pytest.mark.asyncio
@pytest.mark.parametrize("logo_mode", ["watermark", "both"])
async def test_stamp_modes_store_the_clip_and_its_first_frame_with_the_logo_on(
    db, brand, logo_mode
):
    row = await _run(db, brand, logo_mode, FakeOmni([DONE], clip=mp4(400, 200)))

    assert row["status"] == "succeeded"
    assert _has_logo_stamp(db.videos[row["poster_path"]])
    assert _has_logo_stamp(first_frame_jpeg(db.videos[row["video_path"]]))


@pytest.mark.asyncio
@pytest.mark.parametrize("logo_mode", ["watermark", "both"])
async def test_a_logo_that_cannot_be_stamped_fails_the_copy(db, brand, logo_mode):
    downloads = []
    omni = FakeOmni([DONE], clip=mp4(400, 200))
    omni.on_download = downloads.append
    if logo_mode == "both":
        # The Logo is readable while the prompt is made, and gone by the time it is stamped.
        omni.on_get = lambda _interaction_id: db.objects.clear()
    else:
        db.objects.clear()

    row = await _run(db, brand, logo_mode, omni)

    assert (row["status"], row["error_code"]) == ("failed", "STORAGE_FAILED")
    assert len(downloads) == 3
    assert db.videos == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("logo_mode", ["none", "prompt"])
async def test_other_modes_store_the_clip_as_google_made_it(db, brand, logo_mode):
    clip = mp4(400, 200)

    row = await _run(db, brand, logo_mode, FakeOmni([DONE], clip=clip))

    assert db.videos[row["video_path"]] == clip
    assert not _has_logo_stamp(db.videos[row["poster_path"]])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("logo_mode", "shown"),
    [("none", False), ("prompt", True), ("watermark", False), ("both", True)],
)
async def test_prompt_and_both_show_google_the_logo_and_ask_for_it(db, brand, logo_mode, shown):
    omni = FakeOmni([DONE], clip=mp4(400, 200))

    await _run(db, brand, logo_mode, omni)

    [request] = omni.requests
    assert request["logo"] == (InlineImage(LOGO, "image/png") if shown else None)
    assert (LOGO_LINE in request["prompt"]) == shown


@pytest.mark.asyncio
async def test_prompt_mode_without_a_logo_makes_the_video_without_one(db, brand_without_logo):
    omni = FakeOmni([DONE], clip=mp4())

    row = await _run(db, brand_without_logo, "prompt", omni)

    [request] = omni.requests
    assert row["status"] == "succeeded"
    assert request["logo"] is None
    assert LOGO_LINE not in request["prompt"]


@pytest.mark.asyncio
async def test_a_refused_logo_is_left_out_and_only_asked_for_in_the_prompt(db, brand):
    omni = FakeOmni([DONE], clip=mp4(), logo_error=REFUSED)

    row = await _run(db, brand, "prompt", omni)

    assert row["status"] == "succeeded"
    first, second = omni.requests
    assert first["logo"] is not None
    assert second == {**first, "logo": None, "prompt": second["prompt"]}
    assert LOGO_LINE in first["prompt"]
    assert "image" not in second["prompt"].split("=== LOGO ===")[1]
    assert "Show the brand's logo clearly at least once" in second["prompt"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("seconds_each", "outcome"), [(119, ("succeeded", None)), (121, ("failed", "TIMEOUT"))]
)
async def test_both_tries_share_the_240_seconds_google_has_to_accept(
    db, brand, seconds_each, outcome
):
    clock = FakeClock()
    omni = FakeOmni([DONE], clip=mp4(), logo_error=REFUSED)
    omni.on_create = lambda: clock.sleep(seconds_each)

    row = await _run(db, brand, "prompt", omni, clock)

    assert len(omni.requests) == 2
    assert (row["status"], row["error_code"]) == outcome


@pytest.mark.asyncio
async def test_a_video_refused_without_the_logo_too_fails_with_the_second_reason(db, brand):
    blocked = InputRefusedError("CONTENT_POLICY", "Google blocked this prompt.")
    omni = FakeOmni(logo_error=REFUSED, create_error=blocked)

    row = await _run(db, brand, "prompt", omni)

    assert (row["status"], row["error_code"]) == ("failed", "CONTENT_POLICY")
    assert len(omni.requests) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("logo_mode", "error"),
    [
        ("none", REFUSED),
        ("watermark", REFUSED),
        ("prompt", ProviderError("RATE_LIMITED", "Google stopped this video.")),
    ],
    ids=["no Logo", "Logo only stamped", "not about the Logo"],
)
async def test_other_refusals_are_not_tried_again(db, brand, logo_mode, error):
    omni = FakeOmni(create_error=error)

    row = await _run(db, brand, logo_mode, omni)

    assert (row["status"], row["error_code"]) == ("failed", error.code)
    assert len(omni.requests) == 1
