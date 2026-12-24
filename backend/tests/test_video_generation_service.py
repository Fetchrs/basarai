import threading

import pytest

from app.core.auth import User
from app.services import brand_kits, brands, generations
from app.services.errors import (
    GenerationLimitReachedError,
    InvalidInputError,
    MissingProviderKeyError,
)
from app.services.providers.base import ProviderError
from app.services.providers.gemini_omni import Interaction
from tests.fakes import FakeBackground, FakeOmni, FakeSupabase, ago, mp4

ALICE = User(id="user-alice", email="alice@example.com")
RUNNING = Interaction("in_progress")
DONE = Interaction("completed")
REFUSED = ProviderError("CONTENT_POLICY", "The provider refused this prompt.")


@pytest.fixture(autouse=True)
def no_waiting_between_polls(monkeypatch):
    monkeypatch.setattr(generations, "VIDEO_POLL_SECONDS", 0)


@pytest.fixture
def db():
    return FakeSupabase()


@pytest.fixture
def brand(db):
    row = db.add_brand(ALICE.id, "Acme")
    return brands.get_owned_brand(db, ALICE, row["id"])


@pytest.fixture
def key(db, brand):
    return db.add_active_key(brand.id, "gemini", secret="gemini-key")


def _start(db, brand, omni=None, background=None, **overrides):
    return generations.start_video_generation(
        db,
        brand,
        {"prompt": "A cosy café at dawn", "platform_preset": "instagram_reel", **overrides},
        omni=omni or FakeOmni(),
        run_in_background=background or FakeBackground(),
    )


async def _run(db, brand, omni) -> dict:
    """Start a video, run its background work, return the Generation it left."""
    background = FakeBackground()
    started = await _start(db, brand, omni, background)
    await background.run_all()
    return generations.get_generation(db, brand, started["id"])


@pytest.mark.asyncio
async def test_a_started_video_is_pending_with_its_length_model_and_cost_estimate(db, brand, key):
    background = FakeBackground()

    row = await _start(
        db, brand, background=background, platform_preset="youtube_video", length_seconds=12
    )

    assert generations.get_generation(db, brand, row["id"]) == row
    assert (row["status"], row["kind"], row["provider"]) == ("pending", "video", "gemini")
    assert (row["length_seconds"], row["cost_estimate_usd"]) == (12, 0.83)
    assert (row["width"], row["height"]) == (1280, 720)
    assert row["model"] == "gemini-omni-1.2-flash"
    assert row["logo_mode"] == "none"
    assert len(background.queued) == 1
    background.queued.pop().close()


@pytest.mark.asyncio
async def test_a_video_is_8_seconds_long_unless_asked_otherwise(db, brand, key):
    background = FakeBackground()
    row = await _start(db, brand, background=background)
    background.queued.pop().close()

    assert (row["length_seconds"], row["cost_estimate_usd"]) == (8, 0.56)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_input",
    [{"prompt": "  a "}, {"platform_preset": "instagram_story"}, {"length_seconds": 5}],
    ids=["short prompt", "image preset", "unoffered length"],
)
async def test_invalid_input_is_refused_before_anything_is_stored(db, brand, key, bad_input):
    with pytest.raises(InvalidInputError):
        await _start(db, brand, **bad_input)

    assert db.rows("generations") == []


@pytest.mark.asyncio
async def test_a_brand_without_a_gemini_key_is_refused_before_anything_is_stored(db, brand):
    db.add_active_key(brand.id, "openai")

    with pytest.raises(MissingProviderKeyError):
        await _start(db, brand)

    assert db.rows("generations") == []


@pytest.mark.asyncio
async def test_images_in_progress_count_against_a_video_start(db, brand, key):
    for _ in range(3):
        db.add_generation(
            brand.id, status="processing", image_path=None, completed_at=None,
            created_at=ago(seconds=5),
        )

    with pytest.raises(GenerationLimitReachedError):
        await _start(db, brand)

    assert len(db.rows("generations")) == 3


@pytest.mark.asyncio
async def test_a_finished_video_has_its_clip_and_first_frame_stored(db, brand, key):
    clip = mp4()

    row = await _run(db, brand, FakeOmni([RUNNING, RUNNING, DONE], clip=clip))

    assert (row["status"], row["error_code"]) == ("succeeded", None)
    assert row["completed_at"] is not None
    assert row["image_path"] is None
    assert db.videos[row["video_path"]] == clip
    assert db.videos[row["poster_path"]].startswith(b"\xff\xd8")
    assert db.objects == {}


@pytest.mark.asyncio
async def test_a_running_video_is_processing_with_its_interaction_id_saved(db, brand, key):
    omni = FakeOmni([RUNNING, DONE], clip=mp4())
    seen = []

    def look(_interaction_id):
        [row] = db.rows("generations")
        seen.append((row["status"], row["provider_request_id"], row["sent_at"] is not None))

    omni.on_get = look
    await _run(db, brand, omni)

    assert seen == [("processing", "int_1", True)] * 2


@pytest.mark.asyncio
async def test_gemini_is_sent_the_prompt_composed_from_the_brand_kit_and_the_request(
    db, brand, key
):
    brand_kits.update_brand_kit(
        db, brand, {"tone": "playful", "audience": "students", "colors": ["#2563EB"]}
    )
    omni = FakeOmni([DONE], clip=mp4())

    await _run(db, brand, omni)

    [request] = omni.requests
    prompt = request.pop("prompt")
    assert "one continuous shot" in prompt
    assert "Target audience: students" in prompt
    assert "bright blue" in prompt
    assert "Full-screen vertical." in prompt
    assert prompt.endswith("A cosy café at dawn")
    assert request == {
        "api_key": "gemini-key",
        "model": "gemini-omni-1.2-flash",
        "aspect_ratio": "9:16",
        "length_seconds": 8,
        "logo": None,
    }


@pytest.mark.asyncio
async def test_an_unfinished_brand_kit_stays_out_of_the_video_prompt(db, brand, key):
    brand_kits.update_brand_kit(db, brand, {"tone": "playful"})
    omni = FakeOmni([DONE], clip=mp4())

    await _run(db, brand, omni)

    [request] = omni.requests
    assert "BRAND IDENTITY" not in request["prompt"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "omni",
    [
        FakeOmni(create_error=REFUSED),
        FakeOmni([RUNNING, Interaction("failed", REFUSED)]),
    ],
    ids=["refused at once", "failed while running"],
)
async def test_a_provider_failure_marks_the_video_failed_with_its_reason(db, brand, key, omni):
    row = await _run(db, brand, omni)

    assert (row["status"], row["error_code"], row["error_message"]) == (
        "failed", "CONTENT_POLICY", "The provider refused this prompt.",
    )
    assert db.videos == {}


@pytest.mark.asyncio
async def test_a_poll_that_cannot_reach_google_does_not_lose_the_video(db, brand, key):
    unreachable = ProviderError("NETWORK", "Could not reach the provider.")

    row = await _run(db, brand, FakeOmni([unreachable, DONE], clip=mp4()))

    assert row["status"] == "succeeded"


@pytest.mark.asyncio
async def test_a_key_revoked_while_the_video_runs_fails_it(db, brand, key):
    revoked = ProviderError("INVALID_KEY", "Your provider key was rejected.")

    row = await _run(db, brand, FakeOmni([revoked]))

    assert (row["status"], row["error_code"]) == ("failed", "INVALID_KEY")


@pytest.mark.asyncio
async def test_a_video_google_never_finishes_times_out(db, brand, key, monkeypatch):
    monkeypatch.setattr(generations, "VIDEO_TIMEOUT_SECONDS", 0.05)

    row = await _run(db, brand, FakeOmni([RUNNING]))

    assert (row["status"], row["error_code"]) == ("failed", "TIMEOUT")


@pytest.mark.asyncio
async def test_a_clip_that_cannot_be_read_marks_the_video_failed(db, brand, key):
    row = await _run(db, brand, FakeOmni([DONE], clip=b"not a video"))

    assert (row["status"], row["error_code"]) == ("failed", "INTERNAL_ERROR")
    assert db.videos == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("refused", [".jpg", ".mp4"])
async def test_a_failed_upload_leaves_no_files(db, brand, key, refused):
    db.refused_upload = refused

    row = await _run(db, brand, FakeOmni([DONE], clip=mp4()))

    assert row["status"] == "failed"
    assert db.videos == {}


@pytest.mark.asyncio
async def test_a_video_read_while_it_is_stored_late_still_succeeds(db, brand, key):
    omni = FakeOmni([DONE], clip=mp4())

    def finish_at_the_provider_timeout(_interaction_id):
        # Google used all its time, and storing the clip then took another minute.
        [row] = db.rows("generations")
        row["created_at"] = ago(seconds=generations.VIDEO_TIMEOUT_SECONDS + 60)
        generations.get_generation(db, brand, row["id"])
        generations.list_generations(db, brand)

    omni.on_get = finish_at_the_provider_timeout
    row = await _run(db, brand, omni)

    assert row["status"] == "succeeded"


def test_a_video_whose_work_is_gone_reads_as_failed(db, brand):
    lost = [
        db.add_generation(
            brand.id, kind="video", status="processing", image_path=None, completed_at=None,
            created_at=ago(minutes=10),
        )
        for _ in range(2)
    ]

    assert generations.get_generation(db, brand, lost[0]["id"])["error_code"] == "INTERRUPTED"
    assert {r["error_code"] for r in generations.list_generations(db, brand).rows} == {"INTERRUPTED"}


@pytest.mark.asyncio
async def test_a_video_deleted_while_running_leaves_no_files(db, brand, key):
    omni = FakeOmni([DONE], clip=mp4())
    omni.on_get = lambda _id: db.rows("generations").clear()
    background = FakeBackground()

    await _start(db, brand, omni, background)
    await background.run_all()

    assert db.rows("generations") == []
    assert db.videos == {}


@pytest.mark.asyncio
async def test_deleting_a_video_removes_its_clip_and_first_frame(db, brand, key):
    row = await _run(db, brand, FakeOmni([DONE], clip=mp4()))

    generations.delete_generation(db, brand, row["id"])

    assert db.rows("generations") == []
    assert db.videos == {}


@pytest.mark.asyncio
async def test_a_video_never_blocks_the_event_loop_on_database_or_storage(db, brand, key):
    background = FakeBackground()
    db.calling_threads.clear()

    await _start(db, brand, FakeOmni([DONE], clip=mp4()), background)
    await background.run_all()

    assert db.rows("generations")[0]["status"] == "succeeded"
    assert threading.get_ident() not in db.calling_threads
