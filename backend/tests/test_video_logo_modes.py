"""How a video uses the Brand's Logo: stamped on, shown to the model, both, or not at all."""

import asyncio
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
from tests.fakes import (
    FakeBackground,
    FakeClock,
    FakeOmni,
    FakeSupabase,
    Restart,
    fail_next_call,
    mp4,
    png,
)

ALICE = User(id="user-alice", email="alice@example.com")
LOGO = png(120, 60, "lime")
DONE = Interaction("completed")
LOGO_LINE = "The extra image is the brand's logo."
NO_LOGO_WARNING = (
    "Basar didn't stamp the Logo on this video. The Logo was deleted before the video was finished."
)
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


def _delete_logo(db) -> None:
    """The User deletes the Logo, as the Brand's Settings page does."""
    db.objects.clear()
    db.rows("brands")[0]["logo_path"] = None


def _replace_logo(db) -> None:
    """The User uploads a blue JPEG over the green PNG, which is then removed."""
    db.objects.clear()
    db.rows("brands")[0]["logo_path"] = "brands/acme/logo.jpg"
    db.objects["brands/acme/logo.jpg"] = png(120, 60, "blue")


def _stamp_color(frame: bytes) -> str:
    """The strongest color where a red 400 x 200 frame has its stamp; red when it has none."""
    pixel = Image.open(io.BytesIO(frame)).convert("RGB").getpixel((350, 165))
    return ("red", "green", "blue")[pixel.index(max(pixel))]


def _has_logo_stamp(frame: bytes) -> bool:
    return _stamp_color(frame) == "green"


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
    db.objects[brand.logo_path] = b"not an image"

    row = await _run(db, brand, logo_mode, omni)

    assert (row["status"], row["error_code"]) == ("failed", "STORAGE_FAILED")
    assert len(downloads) == 3
    assert db.videos == {}


# The User changes the Logo while a video is being made


@pytest.mark.asyncio
@pytest.mark.parametrize("logo_mode", ["watermark", "both"])
@pytest.mark.parametrize("change", [_delete_logo, _replace_logo])
async def test_a_video_is_stamped_with_the_logo_it_was_started_with(db, brand, logo_mode, change):
    omni = FakeOmni([DONE], clip=mp4(400, 200))
    omni.on_get = lambda _interaction_id: change(db)

    row = await _run(db, brand, logo_mode, omni)

    assert (row["status"], row["warnings"]) == ("succeeded", [])
    assert _has_logo_stamp(db.videos[row["poster_path"]])


@pytest.mark.asyncio
@pytest.mark.parametrize("logo_mode", ["watermark", "both"])
async def test_a_logo_deleted_before_the_video_is_sent_stops_it_before_google_bills(
    db, brand, logo_mode
):
    omni = FakeOmni([DONE], clip=mp4(400, 200))
    _delete_logo(db)

    row = await _run(db, brand, logo_mode, omni)

    assert omni.requests == []
    assert (row["status"], row["error_code"]) == ("failed", "LOGO_REQUIRED")
    assert "Logo was deleted" in row["error_message"]
    assert "You weren't charged" in row["error_message"]


@pytest.mark.asyncio
async def test_a_logo_deleted_before_the_video_is_sent_is_only_left_out_of_the_prompt(db, brand):
    omni = FakeOmni([DONE], clip=mp4())
    _delete_logo(db)

    row = await _run(db, brand, "prompt", omni)

    [request] = omni.requests
    assert (row["status"], request["logo"]) == ("succeeded", None)
    assert LOGO_LINE not in request["prompt"]


async def _start_then_restart(db, brand, logo_mode: str, omni) -> dict:
    """Start a video, and end the process while Google makes it."""

    def stop(_interaction_id):
        raise Restart

    omni.on_get = stop
    background = FakeBackground()
    started = await _start(db, brand, logo_mode, omni, background)
    with pytest.raises(Restart):
        await background.run_all()
    omni.on_get = lambda _interaction_id: None
    return started


async def _scan(db, omni, background=None) -> None:
    """What a running Basar does on a timer; also runs the work unless given a `background`."""
    runs_here = background is None
    background = background or FakeBackground()
    await generations.scan_generations(
        db, omni=omni, clock=FakeClock(), run_in_background=background
    )
    if runs_here:
        await background.run_all()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [lambda _db: None, _replace_logo], ids=["kept", "replaced"])
async def test_after_a_restart_a_video_gets_the_logo_the_brand_has_now(db, brand, change):
    omni = FakeOmni([DONE], clip=mp4(400, 200))
    started = await _start_then_restart(db, brand, "watermark", omni)
    change(db)

    await _scan(db, omni)

    row = generations.get_generation(db, brand, started["id"])
    assert (row["status"], row["warnings"]) == ("succeeded", [])
    expected = "blue" if change is _replace_logo else "green"
    assert _stamp_color(db.videos[row["poster_path"]]) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("logo_mode", ["watermark", "both"])
@pytest.mark.parametrize(
    "delete",
    [_delete_logo, lambda db: db.objects.clear()],
    ids=["deleted", "file already gone"],
)
async def test_after_a_restart_without_a_logo_the_clip_is_kept_and_a_warning_says_so(
    db, brand, logo_mode, delete
):
    clip = mp4(400, 200)
    omni = FakeOmni([DONE], clip=clip)
    started = await _start_then_restart(db, brand, logo_mode, omni)
    db.rows("generations")[0]["warnings"] = ["About the Start Image."]
    delete(db)

    await _scan(db, omni)

    row = generations.get_generation(db, brand, started["id"])
    assert row["status"] == "succeeded"
    assert db.videos[row["video_path"]] == clip
    assert row["warnings"] == ["About the Start Image.", NO_LOGO_WARNING]


@pytest.mark.asyncio
async def test_after_a_restart_modes_that_stamp_nothing_warn_about_no_logo(db, brand):
    omni = FakeOmni([DONE], clip=mp4())
    started = await _start_then_restart(db, brand, "prompt", omni)
    _delete_logo(db)

    await _scan(db, omni)

    row = generations.get_generation(db, brand, started["id"])
    assert (row["status"], row["warnings"]) == ("succeeded", [])


@pytest.mark.asyncio
async def test_a_logo_that_cannot_be_read_for_a_moment_still_ends_up_on_the_video(db, brand):
    omni = FakeOmni([DONE], clip=mp4(400, 200))
    started = await _start_then_restart(db, brand, "watermark", omni)

    fail_next_call(db, "download", brand.logo_path)
    await _scan(db, omni)
    await _scan(db, omni)

    row = generations.get_generation(db, brand, started["id"])
    assert (row["status"], row["warnings"]) == ("succeeded", [])
    assert _has_logo_stamp(db.videos[row["poster_path"]])


@pytest.mark.asyncio
async def test_another_basar_without_the_logo_does_not_replace_a_stamped_clip(db, brand):
    # Both containers of a deploy work on it, and the Logo is deleted in between.
    omni = FakeOmni([DONE], clip=mp4(400, 200))
    started = await _start_then_restart(db, brand, "watermark", omni)
    first, second = FakeBackground(), FakeBackground()
    await _scan(db, omni, first)
    await _scan(db, omni, second)
    await first.run_all()
    _delete_logo(db)

    await second.run_all()

    row = generations.get_generation(db, brand, started["id"])
    assert (row["status"], row["warnings"]) == ("succeeded", [])
    assert _has_logo_stamp(db.videos[row["poster_path"]])


@pytest.mark.asyncio
async def test_two_basars_storing_a_clip_at_once_keep_each_others_files_apart(db, brand):
    # The first is about to upload its stamped clip when the second, which finds no Logo,
    # stores its own and finishes the video.
    omni = FakeOmni([DONE], clip=mp4(400, 200))
    started = await _start_then_restart(db, brand, "watermark", omni)
    first, second = FakeBackground(), FakeBackground()
    await _scan(db, omni, first)
    await _scan(db, omni, second)

    def finish_second(op, _path):
        if op == "upload":
            db.on_call = lambda _op, _name: None
            _delete_logo(db)
            asyncio.run(second.run_all())

    db.on_call = finish_second
    await first.run_all()

    row = generations.get_generation(db, brand, started["id"])
    assert (row["status"], row["warnings"]) == ("succeeded", [NO_LOGO_WARNING])
    assert set(db.videos) == {row["video_path"], row["poster_path"]}
    assert not _has_logo_stamp(db.videos[row["poster_path"]])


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
