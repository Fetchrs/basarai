"""A video that begins from one of the Brand's own images, its Start Image."""

import threading

import pytest

from app.core.auth import User
from app.services import brand_kits, brands, generations
from app.services.errors import InvalidInputError, LogoRequiredError
from app.services.providers.gemini_omni import (
    InlineImage,
    InputRefusedError,
    Interaction,
)
from tests.fakes import FakeBackground, FakeClock, FakeOmni, FakeSupabase, mp4, png

ALICE = User(id="user-alice", email="alice@example.com")
DONE = Interaction("completed")
IMAGE = png(108, 108)


@pytest.fixture
def db():
    return FakeSupabase()


@pytest.fixture
def brand(db):
    """A Brand with a Logo and a Gemini key."""
    row = db.add_brand(ALICE.id, "Acme", logo_path="brands/acme/logo.png")
    db.objects[row["logo_path"]] = png(120, 60, "lime")
    db.add_active_key(row["id"], "gemini")
    return brands.get_owned_brand(db, ALICE, row["id"])


@pytest.fixture
def image(db, brand) -> dict:
    """A succeeded square image of the Brand."""
    row = db.add_generation(brand.id)
    db.objects[row["image_path"]] = IMAGE
    return row


async def _start(db, brand, start_image_id, omni=None, background=None, **overrides) -> dict:
    return await generations.start_video_generation(
        db,
        brand,
        {
            "prompt": "Steam rises from the cup",
            "platform_preset": "instagram_reel",
            "start_image_generation_id": start_image_id,
            **overrides,
        },
        omni=omni or FakeOmni(),
        clock=FakeClock(),
        run_in_background=background or FakeBackground(),
    )


async def _run(db, brand, start_image_id, omni, **overrides) -> dict:
    """Start a video, run its background work, return the Generation it left."""
    background = FakeBackground()
    started = await _start(db, brand, start_image_id, omni, background, **overrides)
    await background.run_all()
    return generations.get_generation(db, brand, started["id"])


async def _started(db, brand, start_image_id, **overrides) -> dict:
    """Start a video and drop its background work."""
    background = FakeBackground()
    row = await _start(db, brand, start_image_id, background=background, **overrides)
    background.queued.pop().close()
    return row


@pytest.mark.asyncio
async def test_gemini_is_sent_the_start_image_and_a_prompt_that_animates_it(db, brand, image):
    brand_kits.update_brand_kit(
        db, brand, {"tone": "playful", "audience": "students", "colors": ["#2563EB"]}
    )
    omni = FakeOmni([DONE], clip=mp4())

    row = await _run(db, brand, image["id"], omni)

    assert (row["status"], row["start_image_generation_id"]) == ("succeeded", image["id"])
    [request] = omni.requests
    assert request["start_image"] == InlineImage(IMAGE, "image/png")
    assert "Animate the provided first frame." in request["prompt"]
    assert "bright blue" not in request["prompt"]


@pytest.mark.asyncio
async def test_a_video_from_the_prompt_alone_has_no_start_image_and_no_warnings(db, brand):
    omni = FakeOmni([DONE], clip=mp4())

    row = await _run(db, brand, None, omni)

    assert (row["start_image_generation_id"], row["warnings"]) == (None, [])
    assert omni.requests[0]["start_image"] is None


@pytest.mark.asyncio
async def test_a_logo_google_refuses_is_left_out_and_the_start_image_stays(db, brand, image):
    refused = InputRefusedError("PROVIDER_CLIENT_ERROR", "The provider rejected this request.")
    omni = FakeOmni([DONE], clip=mp4(), logo_error=refused)

    row = await _run(db, brand, image["id"], omni, logo_mode="prompt")

    assert row["status"] == "succeeded"
    assert [request["logo"] is None for request in omni.requests] == [False, True]
    assert [request["start_image"].data for request in omni.requests] == [IMAGE, IMAGE]
    first, second = (request["prompt"] for request in omni.requests)
    assert "The second image is only a reference for the brand's logo" in first
    assert "second image" not in second


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "unusable",
    [
        {"status": "failed", "image_path": None, "error_code": "TIMEOUT"},
        {"status": "processing", "image_path": None, "completed_at": None},
        {"kind": "video", "platform_preset": "instagram_reel", "image_path": None},
    ],
    ids=["failed image", "unfinished image", "video"],
)
async def test_only_a_succeeded_image_can_be_a_start_image(db, brand, unusable):
    generation = db.add_generation(brand.id, **unusable)

    with pytest.raises(InvalidInputError, match="one of this Brand's finished images"):
        await _start(db, brand, generation["id"])

    assert [row["id"] for row in db.rows("generations")] == [generation["id"]]


@pytest.mark.asyncio
async def test_another_brands_image_is_refused_like_a_missing_one(db, brand):
    # Even when the same User owns both Brands.
    other = db.add_generation(db.add_brand(ALICE.id, "Other")["id"])
    messages = []

    for image_id in (other["id"], "7c9e6679-7425-40de-944b-e07fc1f90ae7"):
        with pytest.raises(InvalidInputError) as raised:
            await _start(db, brand, image_id)
        messages.append(raised.value.message)

    assert messages[0] == messages[1]
    assert [row["id"] for row in db.rows("generations")] == [other["id"]]


@pytest.mark.asyncio
async def test_a_bad_start_image_is_reported_before_a_missing_logo(db):
    row = db.add_brand(ALICE.id, "Plain")
    plain = brands.get_owned_brand(db, ALICE, row["id"])
    image = db.add_generation(plain.id)

    with pytest.raises(InvalidInputError):
        await _start(db, plain, "7c9e6679-7425-40de-944b-e07fc1f90ae7", logo_mode="both")
    with pytest.raises(LogoRequiredError):
        await _start(db, plain, image["id"], logo_mode="both")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("size", "video_preset", "warnings"),
    [
        (
            (1080, 1080), "instagram_reel",
            ["The start image is 1:1, so Google will center-crop it to 9:16."],
        ),
        (
            (1080, 1920), "youtube_video",
            ["The start image is 9:16, so Google will center-crop it to 16:9."],
        ),
        (
            (1200, 630), "facebook_video",
            ["The start image is 1.9:1, so Google will center-crop it to 16:9."],
        ),
        (
            (1500, 500), "x_video",
            ["The start image is 3:1, so Google will center-crop it to 16:9."],
        ),
        ((1080, 1920), "tiktok_video", []),
        ((1200, 675), "linkedin_video", []),
    ],
    ids=["square", "vertical in landscape", "link image", "banner", "vertical", "landscape"],
)
async def test_a_start_image_of_another_shape_is_used_with_a_stored_warning(
    db, brand, size, video_preset, warnings
):
    width, height = size
    image = db.add_generation(brand.id, width=width, height=height)

    row = await _started(db, brand, image["id"], platform_preset=video_preset)

    assert row["warnings"] == warnings
    assert generations.get_generation(db, brand, row["id"])["warnings"] == warnings


@pytest.mark.asyncio
async def test_deleting_the_start_image_keeps_the_video(db, brand, image):
    video = await _run(db, brand, image["id"], FakeOmni([DONE], clip=mp4()))

    await generations.delete_generation(db, brand, image["id"], run_in_background=FakeBackground())

    kept = generations.get_generation(db, brand, video["id"])
    assert (kept["status"], kept["start_image_generation_id"]) == ("succeeded", image["id"])
    assert kept["video_path"] in db.videos


@pytest.mark.asyncio
@pytest.mark.parametrize("gone", ["Generation", "file"])
async def test_a_start_image_deleted_before_the_video_is_sent_stops_it_and_says_so(
    db, brand, image, gone
):
    omni = FakeOmni([DONE], clip=mp4())
    background = FakeBackground()
    started = await _start(db, brand, image["id"], omni, background)
    # Deleting an image removes its file first.
    del db.objects[image["image_path"]]
    if gone == "Generation":
        db.rows("generations").remove(next(r for r in db.rows("generations") if r["id"] == image["id"]))

    await background.run_all()

    row = generations.get_generation(db, brand, started["id"])
    assert omni.requests == []
    assert (row["status"], row["error_code"]) == ("failed", "START_IMAGE_DELETED")
    assert "Start Image was deleted" in row["error_message"]
    assert "You weren't charged" in row["error_message"]


@pytest.mark.asyncio
async def test_the_start_image_never_blocks_the_event_loop(db, brand, image):
    background = FakeBackground()
    db.calling_threads.clear()

    await _start(db, brand, image["id"], FakeOmni([DONE], clip=mp4()), background)
    await background.run_all()

    assert db.rows("generations")[-1]["status"] == "succeeded"
    assert threading.get_ident() not in db.calling_threads
