import asyncio
import io
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from PIL import Image

from app.core.auth import User
from app.models.generation import GenerateRequest
from app.services import brands, generations
from app.services.errors import (
    BrandNotFoundError,
    GenerationLimitReachedError,
    GenerationNotFoundError,
    InvalidInputError,
    LogoRequiredError,
    MissingProviderKeyError,
    StorageFailedError,
)
from app.services.providers.base import ProviderError, ProviderResult
from tests.fakes import (
    FakeBackground,
    FakeStorageError,
    FakeSupabase,
    ago,
    png,
    provider_raising,
    provider_returning,
)

ALICE = User(id="user-alice", email="alice@example.com")
BOB = User(id="user-bob", email="bob@example.com")






def _request(**overrides) -> GenerateRequest:
    return GenerateRequest(
        prompt=overrides.pop("prompt", "A cosy café at dawn"),
        provider=overrides.pop("provider", "openai"),
        platform_preset=overrides.pop("platform_preset", "instagram_post"),
        logo_mode=overrides.pop("logo_mode", "none"),
    )


@pytest.fixture
def db():
    return FakeSupabase()


@pytest.fixture
def brand(db):
    row = db.add_brand(ALICE.id, "Acme")
    return brands.get_owned_brand(db, ALICE, row["id"])


# Ownership


def test_generations_of_another_users_brand_are_unreachable(db):
    bobs = db.add_brand(BOB.id, "Bob Co")

    with pytest.raises(BrandNotFoundError):
        brands.get_owned_brand(db, ALICE, bobs["id"])


@pytest.mark.asyncio
async def test_generation_of_another_brand_reads_as_not_found(db, brand):
    other_brand = db.add_brand(BOB.id, "Bob Co")
    foreign = db.add_generation(other_brand["id"])

    with pytest.raises(GenerationNotFoundError):
        generations.get_generation(db, brand, foreign["id"])
    with pytest.raises(GenerationNotFoundError):
        await generations.delete_generation(db, brand, foreign["id"])
    with pytest.raises(GenerationNotFoundError):
        generations.get_generation(db, brand, str(uuid4()))

    assert foreign["image_path"] in db.objects


# Reading history


def test_get_generation_returns_finished_generation(db, brand):
    gen = db.add_generation(brand.id)

    assert generations.get_generation(db, brand, gen["id"])["id"] == gen["id"]


def test_list_generations_is_newest_first_and_filterable(db, brand):
    old = db.add_generation(brand.id, created_at="2026-01-01T00:00:00+00:00")
    failed = db.add_generation(
        brand.id, status="failed", image_path=None, created_at="2026-02-01T00:00:00+00:00"
    )
    gemini = db.add_generation(
        brand.id, provider="gemini", created_at="2026-03-01T00:00:00+00:00"
    )

    everything = generations.list_generations(db, brand)
    only_failed = generations.list_generations(db, brand, status="failed")
    only_gemini = generations.list_generations(db, brand, provider="gemini")

    assert [r["id"] for r in everything.rows] == [gemini["id"], failed["id"], old["id"]]
    assert everything.next_cursor is None
    assert [r["id"] for r in only_failed.rows] == [failed["id"]]
    assert [r["id"] for r in only_gemini.rows] == [gemini["id"]]


def test_list_generations_includes_running_generations(db, brand):
    pending = db.add_generation(brand.id, status="pending", image_path=None, completed_at=None)
    processing = db.add_generation(
        brand.id, status="processing", image_path=None, completed_at=None
    )

    listed = generations.list_generations(db, brand)

    assert {r["id"] for r in listed.rows} == {pending["id"], processing["id"]}
    assert generations.get_generation(db, brand, processing["id"])["status"] == "processing"


@pytest.mark.parametrize("status", ["pending", "processing", "succeeded", "failed"])
def test_list_generations_filters_by_any_status(db, brand, status):
    for each in ("pending", "processing", "succeeded", "failed"):
        finished = each in ("succeeded", "failed")
        db.add_generation(
            brand.id,
            status=each,
            image_path=None,
            completed_at=ago() if finished else None,
        )

    listed = generations.list_generations(db, brand, status=status)

    assert [r["status"] for r in listed.rows] == [status]


def _add_video(db, brand, **overrides):
    return db.add_generation(
        brand.id,
        **{
            "kind": "video",
            "provider": "gemini",
            "platform_preset": "instagram_reel",
            "image_path": None,
            "video_path": "clip.mp4",
            "poster_path": "clip.jpg",
            "length_seconds": 8,
            "cost_estimate_usd": 0.56,
            **overrides,
        },
    )


def test_list_generations_filters_by_kind_and_preset(db, brand):
    image = db.add_generation(brand.id, platform_preset="instagram_story")
    reel = _add_video(db, brand)
    story = _add_video(db, brand, platform_preset="instagram_story_video")

    def listed(**filters):
        return {r["id"] for r in generations.list_generations(db, brand, **filters).rows}

    assert listed(kind="image") == {image["id"]}
    assert listed(kind="video") == {reel["id"], story["id"]}
    assert listed(platform_preset="instagram_story") == {image["id"]}
    assert listed(kind="video", platform_preset="instagram_story_video") == {story["id"]}


def test_counts_by_kind_cover_every_page_and_only_this_brand(db, brand):
    for _ in range(generations.HISTORY_PAGE_SIZE + 1):
        db.add_generation(brand.id)
    _add_video(db, brand)
    db.add_generation(db.add_brand(ALICE.id, "Other")["id"])

    assert generations.count_generations_by_kind(db, brand) == {"image": 25, "video": 1}


def test_counts_by_kind_follow_the_other_filters(db, brand):
    db.add_generation(brand.id, provider="openai")
    db.add_generation(brand.id, provider="gemini")
    _add_video(db, brand)
    _add_video(
        db, brand, status="failed", video_path=None, poster_path=None, platform_preset="x_video"
    )

    def counts(**filters):
        return generations.count_generations_by_kind(db, brand, **filters)

    assert counts(provider="gemini") == {"image": 1, "video": 2}
    assert counts(status="failed") == {"image": 0, "video": 1}
    assert counts(platform_preset="instagram_reel") == {"image": 0, "video": 1}
    with pytest.raises(InvalidInputError):
        counts(status="exploded")


def test_list_generations_pages_after_a_full_page(db, brand):
    for day in range(1, generations.HISTORY_PAGE_SIZE + 2):
        db.add_generation(brand.id, created_at=f"2026-01-{day:02d}T00:00:00+00:00")

    page = generations.list_generations(db, brand)

    assert len(page.rows) == generations.HISTORY_PAGE_SIZE
    assert page.next_cursor is not None


@pytest.mark.parametrize(
    "filters",
    [
        {"provider": "midjourney"},
        {"status": "exploded"},
        {"kind": "gif"},
        {"platform_preset": "myspace_post"},
        {"cursor": "not-a-cursor!!"},
    ],
)
def test_list_generations_rejects_invalid_filters(db, brand, filters):
    with pytest.raises(InvalidInputError):
        generations.list_generations(db, brand, **filters)


# Deleting


@pytest.mark.asyncio
async def test_delete_generation_removes_row_and_stored_image(db, brand):
    gen = db.add_generation(brand.id)

    await generations.delete_generation(db, brand, gen["id"])

    assert gen["image_path"] not in db.objects
    with pytest.raises(GenerationNotFoundError):
        generations.get_generation(db, brand, gen["id"])


@pytest.mark.asyncio
async def test_delete_generation_tolerates_already_missing_image(db, brand):
    gen = db.add_generation(brand.id)
    db.storage_error = FakeStorageError("Object not found", status=404, code="NotFound")

    await generations.delete_generation(db, brand, gen["id"])

    with pytest.raises(GenerationNotFoundError):
        generations.get_generation(db, brand, gen["id"])


@pytest.mark.asyncio
async def test_delete_generation_keeps_row_when_storage_fails(db, brand):
    gen = db.add_generation(brand.id)
    db.storage_error = FakeStorageError("Storage unavailable", status=500)

    with pytest.raises(StorageFailedError) as exc_info:
        await generations.delete_generation(db, brand, gen["id"])

    assert exc_info.value.code == "STORAGE_DELETE_FAILED"
    assert generations.get_generation(db, brand, gen["id"])["id"] == gen["id"]


# Starting a Generation






@pytest.mark.asyncio
async def test_generation_is_pending_until_background_work_stores_the_image(db, brand):
    db.add_active_key(brand.id, "openai")
    background = FakeBackground()

    started = await generations.start_generation(
        db, brand, _request(), call_provider=provider_returning(png()), run_in_background=background
    )

    assert started["status"] == "pending"
    assert generations.get_generation(db, brand, started["id"])["status"] == "pending"

    await background.run_all()

    row = generations.get_generation(db, brand, started["id"])
    assert row["status"] == "succeeded"
    assert row["provider_request_id"] == "req_123"
    assert row["completed_at"] is not None
    stored = Image.open(io.BytesIO(db.objects[row["image_path"]]))
    assert stored.size == (1080, 1080)


@pytest.mark.asyncio
async def test_generation_is_processing_while_the_provider_works(db, brand):
    db.add_active_key(brand.id, "openai")
    background = FakeBackground()
    seen = []

    async def provider(_provider, **_kwargs):
        [row] = db.rows("generations")
        seen.append(row["status"])
        return ProviderResult(image_bytes=png(), request_id="req_123")

    await generations.start_generation(
        db, brand, _request(), call_provider=provider, run_in_background=background
    )
    await background.run_all()

    assert seen == ["processing"]


@pytest.mark.asyncio
async def test_start_generation_accepts_raw_input(db, brand):
    db.add_active_key(brand.id, "openai")
    background = FakeBackground()

    row = await generations.start_generation(
        db,
        brand,
        {"prompt": "A cosy café", "provider": "openai", "platform_preset": "instagram_post"},
        call_provider=provider_returning(png()),
        run_in_background=background,
    )
    await background.run_all()

    assert row["logo_mode"] == "none"


@pytest.mark.asyncio
async def test_start_generation_rejects_invalid_input(db, brand):
    with pytest.raises(InvalidInputError):
        await generations.start_generation(
            db, brand, {"prompt": "A cosy café", "provider": "dalle", "platform_preset": "instagram_post"}
        )
    assert db.rows("generations") == []


@pytest.mark.asyncio
@pytest.mark.parametrize("logo_mode", ["watermark", "both"])
async def test_logo_modes_that_stamp_the_logo_require_a_logo(db, brand, logo_mode):
    db.add_active_key(brand.id, "openai")

    with pytest.raises(LogoRequiredError):
        await generations.start_generation(db, brand, _request(logo_mode=logo_mode))
    assert db.rows("generations") == []


@pytest.mark.asyncio
async def test_missing_provider_key_is_reported_before_anything_is_stored(db, brand):
    db.add_active_key(brand.id, "openai")

    with pytest.raises(MissingProviderKeyError) as exc_info:
        await generations.start_generation(db, brand, _request(provider="gemini"))

    assert "Gemini" in exc_info.value.message
    assert db.rows("generations") == []


@pytest.mark.asyncio
async def test_provider_failure_marks_generation_failed_with_its_reason(db, brand):
    db.add_active_key(brand.id, "openai")
    background = FakeBackground()
    refused = ProviderError("CONTENT_POLICY", "The provider refused this prompt.")

    started = await generations.start_generation(
        db, brand, _request(), call_provider=provider_raising(refused), run_in_background=background
    )
    await background.run_all()

    row = generations.get_generation(db, brand, started["id"])
    assert (row["status"], row["error_code"], row["error_message"]) == (
        "failed",
        "CONTENT_POLICY",
        "The provider refused this prompt.",
    )
    assert row["image_path"] is None
    assert row["completed_at"] is not None


@pytest.mark.asyncio
async def test_provider_timeout_marks_generation_failed(db, brand, monkeypatch):
    db.add_active_key(brand.id, "openai")
    background = FakeBackground()

    async def never_answers(**_kwargs):
        await asyncio.sleep(10)

    monkeypatch.setattr(generations, "openai_generate", never_answers)
    monkeypatch.setattr(generations, "PROVIDER_TIMEOUT_SECONDS", 0.01)

    started = await generations.start_generation(db, brand, _request(), run_in_background=background)
    await background.run_all()

    row = generations.get_generation(db, brand, started["id"])
    assert (row["status"], row["error_code"]) == ("failed", "TIMEOUT")


@pytest.mark.asyncio
async def test_unexpected_failure_after_the_provider_marks_generation_failed(db, brand):
    db.add_active_key(brand.id, "openai")
    background = FakeBackground()

    started = await generations.start_generation(
        db, brand, _request(), call_provider=provider_returning(b"not an image"),
        run_in_background=background,
    )
    await background.run_all()

    row = generations.get_generation(db, brand, started["id"])
    assert (row["status"], row["error_code"]) == ("failed", "INTERNAL_ERROR")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "provider_call",
    [
        provider_returning(png()),
        provider_raising(ProviderError("CONTENT_POLICY", "The provider refused this prompt.")),
    ],
    ids=["succeeds", "fails"],
)
async def test_a_generation_never_blocks_the_event_loop_on_database_or_storage(db, provider_call):
    row = db.add_brand(ALICE.id, "Stamped", logo_path="brands/stamped/logo.png")
    db.objects[row["logo_path"]] = png(32, 32)
    db.add_active_key(row["id"], "openai")
    owned = brands.get_owned_brand(db, ALICE, row["id"])
    background = FakeBackground()
    db.calling_threads.clear()

    started = await generations.start_generation(
        db, owned, _request(logo_mode="watermark"),
        call_provider=provider_call, run_in_background=background,
    )
    await background.run_all()

    assert db.rows("generations")[0]["status"] in ("succeeded", "failed")
    assert started["status"] == "pending"
    assert db.calling_threads
    assert threading.get_ident() not in db.calling_threads


# Stuck Generations: background work dies with the process, so old in-progress rows end.


def _in_progress(db, brand, status="processing", **age):
    return db.add_generation(
        brand.id, status=status, image_path=None, completed_at=None, created_at=ago(**age)
    )


@pytest.mark.parametrize("status", ["pending", "processing"])
def test_generation_in_progress_past_the_provider_timeout_reads_as_failed(db, brand, status):
    stuck = _in_progress(db, brand, status, minutes=10)

    row = generations.get_generation(db, brand, stuck["id"])

    assert (row["status"], row["error_code"]) == ("failed", "INTERRUPTED")
    assert row["error_message"]
    assert row["completed_at"] is not None


def test_generation_in_progress_within_the_provider_timeout_stays_in_progress(db, brand):
    running = _in_progress(db, brand, seconds=30)

    assert generations.get_generation(db, brand, running["id"])["status"] == "processing"


def test_history_reports_stuck_generations_as_failed(db, brand):
    stuck = _in_progress(db, brand, minutes=10)
    running = _in_progress(db, brand, seconds=30)

    failed = generations.list_generations(db, brand, status="failed")
    in_progress = generations.list_generations(db, brand, status="processing")

    assert [r["id"] for r in failed.rows] == [stuck["id"]]
    assert [r["id"] for r in in_progress.rows] == [running["id"]]


@pytest.mark.asyncio
async def test_background_work_finishing_after_its_generation_was_reported_stuck_changes_nothing(
    db, brand
):
    db.add_active_key(brand.id, "openai")
    background = FakeBackground()

    async def slow_provider(_provider, **_kwargs):
        # The process "stalled" here: the row is now old enough to read as stuck.
        [row] = db.rows("generations")
        row["created_at"] = ago(minutes=10)
        generations.get_generation(db, brand, row["id"])
        return ProviderResult(image_bytes=png(), request_id="req_late")

    started = await generations.start_generation(
        db, brand, _request(), call_provider=slow_provider, run_in_background=background
    )
    await background.run_all()

    row = generations.get_generation(db, brand, started["id"])
    assert (row["status"], row["error_code"]) == ("failed", "INTERRUPTED")
    assert not any("generations" in path for path in db.objects)


# In-progress cap: a User may have at most 3 Generations pending or processing at once.


def _still_running(work) -> None:
    """A background runner whose work never ends, so its Generation stays in progress."""
    work.close()


def _start(db, brand, run_in_background=_still_running):
    return generations.start_generation(
        db,
        brand,
        _request(),
        call_provider=provider_returning(png()),
        run_in_background=run_in_background,
    )


@pytest.fixture
def other_brand(db):
    row = db.add_brand(ALICE.id, "Other")
    return brands.get_owned_brand(db, ALICE, row["id"])


@pytest.fixture
def keys(db, brand, other_brand):
    db.add_active_key(brand.id, "openai")
    db.add_active_key(other_brand.id, "openai")


@pytest.mark.asyncio
async def test_fourth_in_progress_start_across_brands_is_refused_and_stores_nothing(
    db, brand, other_brand, keys
):
    _in_progress(db, brand, "pending", seconds=5)
    _in_progress(db, other_brand, "processing", seconds=5)
    await _start(db, other_brand)

    with pytest.raises(GenerationLimitReachedError) as raised:
        await _start(db, brand)

    assert raised.value.code == "GENERATION_LIMIT_REACHED"
    assert len(db.rows("generations")) == 3


@pytest.mark.asyncio
async def test_start_succeeds_again_once_a_generation_finishes(db, brand, keys):
    finishing = FakeBackground()
    await _start(db, brand, run_in_background=finishing)
    await _start(db, brand)
    await _start(db, brand)
    with pytest.raises(GenerationLimitReachedError):
        await _start(db, brand)

    await finishing.run_all()
    started = await _start(db, brand)

    assert started["status"] == "pending"


@pytest.mark.asyncio
async def test_stuck_generations_do_not_count_against_the_limit(db, brand, keys):
    for _ in range(3):
        _in_progress(db, brand, minutes=10)
    await _start(db, brand)
    await _start(db, brand)

    started = await _start(db, brand)

    assert started["status"] == "pending"


@pytest.mark.asyncio
async def test_another_users_generations_do_not_count_against_the_limit(db, brand, keys):
    bobs = brands.get_owned_brand(db, BOB, db.add_brand(BOB.id, "Bob Co")["id"])
    for _ in range(3):
        _in_progress(db, bobs, seconds=5)

    started = await _start(db, brand)

    assert started["status"] == "pending"


def test_parallel_starts_never_leave_more_than_three_in_progress(db, brand, other_brand, keys):
    attempts = 12
    ready = threading.Barrier(attempts)

    def start(target):
        ready.wait()
        try:
            asyncio.run(_start(db, target))
            return "started"
        except GenerationLimitReachedError:
            return "refused"

    targets = [brand if i % 2 else other_brand for i in range(attempts)]
    with ThreadPoolExecutor(max_workers=attempts) as pool:
        outcomes = list(pool.map(start, targets))

    assert outcomes.count("started") == 3
    assert outcomes.count("refused") == attempts - 3
    in_progress = [g for g in db.rows("generations") if g["status"] == "pending"]
    assert len(in_progress) == 3
