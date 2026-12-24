"""Videos that take long, or that Basar restarts under: limits, resume, copy retries, cancel."""

from datetime import datetime, timedelta

import pytest

from app.core.auth import User
from app.services import brands, generations
from app.services.providers.base import ProviderError
from app.services.providers.gemini_omni import Interaction
from tests.fakes import FakeBackground, FakeClock, FakeOmni, FakeSupabase, ago, mp4

ALICE = User(id="user-alice", email="alice@example.com")
RUNNING = Interaction("in_progress")
DONE = Interaction("completed")


@pytest.fixture
def db():
    return FakeSupabase()


@pytest.fixture
def brand(db):
    row = db.add_brand(ALICE.id, "Acme")
    return brands.get_owned_brand(db, ALICE, row["id"])


@pytest.fixture(autouse=True)
def key(db, brand):
    return db.add_active_key(brand.id, "gemini", secret="gemini-key")


@pytest.fixture
def clock():
    return FakeClock()


def _start(db, brand, omni, clock, background):
    return generations.start_video_generation(
        db,
        brand,
        {"prompt": "A cosy café at dawn", "platform_preset": "instagram_reel"},
        omni=omni,
        clock=clock,
        run_in_background=background,
    )


async def _run(db, brand, omni, clock) -> dict:
    """Start a video, run its background work, return the Generation it left."""
    background = FakeBackground()
    started = await _start(db, brand, omni, clock, background)
    await background.run_all()
    return generations.get_generation(db, brand, started["id"], clock=clock)


# How long Google may take


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("seconds", "outcome"), [(239, ("succeeded", None)), (241, ("failed", "TIMEOUT"))]
)
async def test_google_has_240_seconds_to_accept_a_video(db, brand, clock, seconds, outcome):
    omni = FakeOmni([DONE], clip=mp4())
    omni.on_create = lambda: clock.sleep(seconds)

    row = await _run(db, brand, omni, clock)

    assert (row["status"], row["error_code"]) == outcome


@pytest.mark.asyncio
@pytest.mark.parametrize("gives_up", ["Basar's limit", "the HTTP client"])
async def test_a_video_google_never_accepted_does_not_claim_10_minutes_passed(
    db, brand, clock, gives_up
):
    omni = FakeOmni([DONE])
    if gives_up == "Basar's limit":
        omni.on_create = lambda: clock.sleep(1000)
    else:
        omni.create_error = ProviderError("TIMEOUT", "Google didn't finish it within 10 minutes.")

    row = await _run(db, brand, omni, clock)

    assert row["error_code"] == "TIMEOUT"
    assert "10 minutes" not in row["error_message"]
    assert "too long to accept" in row["error_message"]


@pytest.mark.asyncio
async def test_a_video_google_never_finishes_is_cancelled_10_minutes_after_it_was_sent(
    db, brand, clock
):
    omni = FakeOmni([RUNNING])
    omni.on_create = lambda: clock.sleep(200)

    row = await _run(db, brand, omni, clock)

    assert (row["status"], row["error_code"]) == ("failed", "TIMEOUT")
    assert "10 minutes" in row["error_message"]
    assert omni.cancel_requests == ["int_1"]
    waited = datetime.fromisoformat(row["completed_at"]) - datetime.fromisoformat(row["sent_at"])
    assert timedelta(minutes=10) <= waited < timedelta(minutes=10, seconds=10)


@pytest.mark.asyncio
async def test_a_video_reads_as_timed_out_before_google_is_asked_to_cancel_it(db, brand, clock):
    # Otherwise another poller could see the cancelled interaction first and store its reason.
    omni = FakeOmni([RUNNING])
    seen = []
    omni.on_cancel = lambda _id: seen.append(db.rows("generations")[0]["error_code"])

    await _run(db, brand, omni, clock)

    assert seen == ["TIMEOUT"]


@pytest.mark.asyncio
async def test_a_video_times_out_even_when_the_cancel_fails(db, brand, clock):
    omni = FakeOmni([RUNNING])
    omni.cancel_error = ProviderError("NETWORK", "Could not reach the provider.")

    row = await _run(db, brand, omni, clock)

    assert (row["status"], row["error_code"]) == ("failed", "TIMEOUT")


@pytest.mark.asyncio
async def test_a_video_that_takes_minutes_still_succeeds(db, brand, clock):
    # 110 polls, 5 seconds apart: over 9 minutes.
    omni = FakeOmni([RUNNING] * 110 + [DONE], clip=mp4())

    row = await _run(db, brand, omni, clock)

    assert row["status"] == "succeeded"
    assert omni.cancel_requests == []


# Videos whose work died with the process


def _unfinished(db, brand, **overrides) -> dict:
    """A video as a stopped Basar left it."""
    return db.add_generation(
        brand.id,
        **{
            "kind": "video",
            "provider": "gemini",
            "status": "processing",
            "image_path": None,
            "completed_at": None,
            **overrides,
        },
    )


def _read_both_ways(db, brand, row) -> list[tuple]:
    """The status and error code of `row` as History and as its own page show it."""
    [listed] = generations.list_generations(db, brand).rows
    read = generations.get_generation(db, brand, row["id"])
    return [(shown["status"], shown["error_code"]) for shown in (listed, read)]


@pytest.mark.parametrize(
    "age",
    [
        {"status": "pending", "created_at": ago(seconds=305)},
        {"created_at": ago(seconds=310), "sent_at": ago(seconds=305)},
    ],
    ids=["never sent", "sent, but never accepted"],
)
def test_a_video_google_has_not_accepted_after_300_seconds_reads_as_interrupted(db, brand, age):
    video = _unfinished(db, brand, **age)

    assert _read_both_ways(db, brand, video) == [("failed", "INTERRUPTED")] * 2
    [row] = db.rows("generations")
    assert "before Google accepted it" in row["error_message"]


def test_a_video_google_may_still_accept_is_not_interrupted(db, brand):
    # It waited a while before it was sent; the 300 seconds count from then.
    video = _unfinished(db, brand, created_at=ago(seconds=400), sent_at=ago(seconds=290))

    assert _read_both_ways(db, brand, video) == [("processing", None)] * 2


def test_a_video_google_accepted_is_never_interrupted_by_its_age(db, brand):
    video = _unfinished(
        db, brand, created_at=ago(hours=5), sent_at=ago(hours=5), provider_request_id="int_1"
    )

    assert _read_both_ways(db, brand, video) == [("processing", None)] * 2


def test_a_video_google_accepts_while_it_is_being_read_is_not_interrupted(
    db, brand, monkeypatch
):
    video = _unfinished(db, brand, created_at=ago(seconds=310), sent_at=ago(seconds=305))
    read_table = db.table

    def accepted_after_the_first_read(name):
        query = read_table(name)
        if name == "generations":
            monkeypatch.setattr(db, "table", accept_then_read)
        return query

    def accept_then_read(name):
        db.rows("generations")[0]["provider_request_id"] = "int_1"
        return read_table(name)

    monkeypatch.setattr(db, "table", accepted_after_the_first_read)

    assert generations.get_generation(db, brand, video["id"])["status"] == "processing"
