"""Videos that take long, or that Basar restarts under: limits, resume, copy retries, cancel."""

import asyncio
import threading
from datetime import datetime, timedelta

import httpx
import pytest

from app.core.auth import User
from app.services import brands, generations
from app.services.errors import GenerationLimitReachedError
from app.services.providers.base import ProviderError
from app.services.providers.gemini_omni import Interaction
from tests.fakes import (
    FakeBackground,
    FakeClock,
    FakeOmni,
    FakeSupabase,
    Restart,
    ago,
    fail_next_call,
    finish_during_delete,
    mp4,
)
from tests.mcp_support import running_app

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


def _database_down(db, clock, seconds: float = float("inf")) -> None:
    """From now until `seconds` have passed, every database and storage call fails."""
    down_at = clock.now()

    def refuse(_op, _name):
        if (clock.now() - down_at).total_seconds() < seconds:
            raise httpx.ConnectError("Connection refused")

    db.on_call = refuse


def _database_up(db) -> None:
    db.on_call = lambda _op, _name: None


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


@pytest.mark.asyncio
async def test_a_poll_google_answers_with_nonsense_does_not_end_the_wait(db, brand, clock):
    omni = FakeOmni([DONE], clip=mp4())
    answers = iter([KeyError("status")])

    def nonsense_once(_interaction_id):
        for error in answers:
            raise error

    omni.on_get = nonsense_once

    row = await _run(db, brand, omni, clock)

    assert (row["status"], row["error_code"]) == ("succeeded", None)


# Saving Google's id for the video: without it, nobody can collect a clip the User pays for


@pytest.mark.asyncio
@pytest.mark.parametrize("seconds", [1, 90])
async def test_a_database_that_is_away_when_google_accepts_does_not_lose_the_video(
    db, brand, clock, seconds
):
    omni = FakeOmni([DONE], clip=mp4())
    omni.on_create.side_effect = lambda: _database_down(db, clock, seconds)

    row = await _run(db, brand, omni, clock)

    assert (row["status"], row["provider_request_id"]) == ("succeeded", "int_1")
    assert (len(omni.requests), omni.cancel_requests) == (1, [])


@pytest.mark.asyncio
async def test_google_is_asked_to_stop_a_video_whose_id_can_never_be_saved(db, brand, clock):
    omni = FakeOmni([RUNNING])
    omni.on_create.side_effect = lambda: _database_down(db, clock)
    cancelled_at = []
    omni.on_cancel = lambda _id: cancelled_at.append(clock.now())
    sent_at = clock.now()

    background = FakeBackground()
    await _start(db, brand, omni, clock, background)
    await background.run_all()

    assert omni.cancel_requests == ["int_1"]
    assert timedelta(minutes=10) <= cancelled_at[0] - sent_at < timedelta(minutes=10, seconds=10)


@pytest.mark.asyncio
async def test_a_video_whose_id_is_still_being_saved_does_not_read_as_interrupted(
    db, brand, clock, monkeypatch
):
    # The database answers reads but not writes, for longer than a video may go without an id.
    omni = FakeOmni([DONE], clip=mp4())
    back_at = clock.now() + timedelta(seconds=400)

    def read_only(op, _name):
        if op == "update" and clock.now() < back_at:
            raise httpx.ConnectError("Connection refused")

    omni.on_create.side_effect = lambda: setattr(db, "on_call", read_only)
    seen = set()
    sleep = clock.sleep

    async def read_between_tries(seconds):
        _database_up(db)
        read = generations.get_generation(db, brand, db.rows("generations")[0]["id"], clock=clock)
        seen.add((read["status"], read["error_code"]))
        db.on_call = read_only
        await sleep(seconds)

    monkeypatch.setattr(clock, "sleep", read_between_tries)

    row = await _run(db, brand, omni, clock)

    assert row["status"] == "succeeded"
    assert seen == {("processing", None)}


# Copying the finished clip into Storage

UNREACHABLE = ProviderError("NETWORK", "Could not reach the provider.")


def _failing_times(times: int, fail, recover=lambda: None):
    """A FakeOmni.on_download that calls `fail` the first `times` times, then `recover`."""
    tries = []

    def on_download(_interaction_id):
        tries.append(1)
        if len(tries) <= times:
            fail()
        else:
            recover()

    return on_download


def _raise_unreachable():
    raise UNREACHABLE


@pytest.mark.asyncio
async def test_a_download_that_fails_twice_is_tried_again(db, brand, clock):
    clip = mp4()
    omni = FakeOmni([DONE], clip=clip)
    omni.on_download = _failing_times(2, _raise_unreachable)

    row = await _run(db, brand, omni, clock)

    assert row["status"] == "succeeded"
    assert db.videos[row["video_path"]] == clip


@pytest.mark.asyncio
async def test_an_upload_that_fails_twice_is_tried_again(db, brand, clock):
    # The first frame is stored on every try, the clip only on the third.
    omni = FakeOmni([DONE], clip=mp4())
    omni.on_download = _failing_times(
        2,
        fail=lambda: setattr(db, "refused_upload", ".mp4"),
        recover=lambda: setattr(db, "refused_upload", None),
    )

    row = await _run(db, brand, omni, clock)

    assert row["status"] == "succeeded"
    assert set(db.videos) == {row["video_path"], row["poster_path"]}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", ["download", "unreadable clip", "first frame upload", "clip upload"]
)
async def test_a_copy_that_fails_3_times_fails_the_video_and_leaves_no_files(
    db, brand, clock, failure
):
    omni = FakeOmni([DONE], clip=b"not a video" if failure == "unreadable clip" else mp4())
    tries = []

    def on_download(_interaction_id):
        tries.append(clock.now())
        if failure == "download":
            _raise_unreachable()

    omni.on_download = on_download
    db.refused_upload = {"first frame upload": ".jpg", "clip upload": ".mp4"}.get(failure)

    row = await _run(db, brand, omni, clock)

    assert (row["status"], row["error_code"]) == ("failed", "STORAGE_FAILED")
    assert "failed 3 times" in row["error_message"]
    assert db.videos == {}
    # It waits longer each time.
    first, second, third = tries
    assert timedelta(seconds=1) <= second - first < third - second


@pytest.mark.asyncio
async def test_a_finished_interaction_without_a_clip_is_not_blamed_on_the_copy(db, brand, clock):
    omni = FakeOmni([DONE])

    def no_clip(_interaction_id):
        raise ProviderError("EMPTY_RESPONSE", "The provider returned no video.")

    omni.on_download = no_clip

    row = await _run(db, brand, omni, clock)

    assert (row["status"], row["error_code"]) == ("failed", "EMPTY_RESPONSE")


# Picking videos up again after a restart


async def _start_then_restart(db, brand, omni, clock, stop_at="on_get") -> dict:
    """Start a video, and end the process at the first call of that FakeOmni hook."""

    def stop(_interaction_id):
        raise Restart

    hook = getattr(omni, stop_at)
    setattr(omni, stop_at, stop)
    background = FakeBackground()
    started = await _start(db, brand, omni, clock, background)
    with pytest.raises(Restart):
        await background.run_all()
    setattr(omni, stop_at, hook)
    return started


async def _scan(db, omni, clock, background=None) -> None:
    """What a running Basar does on a timer; also runs the work unless given a `background`."""
    runs_here = background is None
    background = background or FakeBackground()
    await generations.scan_generations(db, omni=omni, clock=clock, run_in_background=background)
    if runs_here:
        await background.run_all()


@pytest.mark.asyncio
@pytest.mark.parametrize("stopped_at", ["on_get", "on_download"], ids=["running", "copying"])
async def test_a_restarted_basar_finishes_a_video_google_accepted(db, brand, clock, stopped_at):
    clip = mp4()
    omni = FakeOmni([RUNNING, DONE], clip=clip)
    started = await _start_then_restart(db, brand, omni, clock, stopped_at)
    assert _read_both_ways(db, brand, started) == [("processing", None)] * 2

    await _scan(db, omni, clock)

    row = generations.get_generation(db, brand, started["id"])
    assert row["status"] == "succeeded"
    assert db.videos[row["video_path"]] == clip
    assert db.videos[row["poster_path"]].startswith(b"\xff\xd8")
    assert len(omni.requests) == 1


@pytest.mark.asyncio
async def test_a_restart_between_the_two_uploads_does_not_stop_the_copy(db, brand, clock):
    omni = FakeOmni([DONE], clip=mp4())
    db.refused_upload, db.upload_error = ".mp4", Restart()
    background = FakeBackground()
    started = await _start(db, brand, omni, clock, background)
    with pytest.raises(Restart):
        await background.run_all()
    db.refused_upload = None

    await _scan(db, omni, clock)

    row = generations.get_generation(db, brand, started["id"])
    assert row["status"] == "succeeded"
    assert set(db.videos) == {row["video_path"], row["poster_path"]}


@pytest.mark.asyncio
@pytest.mark.parametrize("whole_brand", [False, True], ids=["video", "Brand"])
async def test_deleting_removes_what_a_stopped_basar_had_uploaded(db, brand, clock, whole_brand):
    omni = FakeOmni([DONE], clip=mp4())
    db.refused_upload, db.upload_error = ".mp4", Restart()
    background = FakeBackground()
    started = await _start(db, brand, omni, clock, background)
    with pytest.raises(Restart):
        await background.run_all()
    assert len(db.videos) == 1
    db.videos["brands/other/generations/kept.mp4"] = b"another Brand's"

    if whole_brand:
        delete = generations.delete_all_generations(
            db, brand, omni=omni, run_in_background=background
        )
    else:
        delete = generations.delete_generation(
            db, brand, started["id"], omni=omni, run_in_background=background
        )
    await delete
    await background.run_all()

    assert set(db.videos) == {"brands/other/generations/kept.mp4"}


@pytest.mark.asyncio
async def test_a_video_google_finished_while_basar_was_down_for_long_is_kept(db, brand, clock):
    omni = FakeOmni([DONE], clip=mp4())
    started = await _start_then_restart(db, brand, omni, clock)
    await clock.sleep(3600)

    await _scan(db, omni, clock)

    assert generations.get_generation(db, brand, started["id"])["status"] == "succeeded"


@pytest.mark.asyncio
async def test_a_restart_does_not_give_google_another_10_minutes(db, brand, clock):
    omni = FakeOmni([RUNNING])
    started = await _start_then_restart(db, brand, omni, clock)
    await clock.sleep(590)

    await _scan(db, omni, clock)

    row = generations.get_generation(db, brand, started["id"])
    assert (row["status"], row["error_code"]) == ("failed", "TIMEOUT")
    assert omni.cancel_requests == ["int_1"]
    waited = datetime.fromisoformat(row["completed_at"]) - datetime.fromisoformat(row["sent_at"])
    assert waited < timedelta(minutes=10, seconds=10)


@pytest.mark.asyncio
async def test_a_video_whose_provider_key_is_gone_after_a_restart_says_so(db, brand, clock):
    omni = FakeOmni([DONE], clip=mp4())
    started = await _start_then_restart(db, brand, omni, clock)
    db.rows("provider_keys").clear()

    await _scan(db, omni, clock)

    row = generations.get_generation(db, brand, started["id"])
    assert (row["status"], row["error_code"]) == ("failed", "NO_ACTIVE_KEY")
    assert "Gemini Provider Key" in row["error_message"]


@pytest.mark.asyncio
async def test_only_videos_google_accepted_are_resumed(db, brand, clock):
    _unfinished(db, brand, sent_at=ago(seconds=10))
    _unfinished(db, brand, status="pending")
    _unfinished(db, brand, kind="image", provider="openai")
    db.add_generation(brand.id, kind="video", provider_request_id="int_9")
    background = FakeBackground()

    await _scan(db, FakeOmni(), clock, background)

    assert background.queued == []


@pytest.mark.asyncio
async def test_resuming_never_blocks_the_event_loop_on_database_or_storage(db, brand, clock):
    omni = FakeOmni([RUNNING, DONE], clip=mp4())
    await _start_then_restart(db, brand, omni, clock)
    db.calling_threads.clear()

    await _scan(db, omni, clock)

    assert db.rows("generations")[0]["status"] == "succeeded"
    assert threading.get_ident() not in db.calling_threads


@pytest.mark.asyncio
async def test_a_video_this_basar_is_working_on_is_not_picked_up_again(
    db, brand, clock, monkeypatch
):
    omni = FakeOmni([RUNNING, DONE], clip=mp4())
    picked_up = FakeBackground()
    sleep = clock.sleep

    async def scan_between_polls(seconds):
        await _scan(db, omni, clock, picked_up)
        await sleep(seconds)

    monkeypatch.setattr(clock, "sleep", scan_between_polls)

    row = await _run(db, brand, omni, clock)

    assert row["status"] == "succeeded"
    assert picked_up.queued == []


# What goes wrong when the database is away as a video ends. The next scan makes up for it.


@pytest.mark.asyncio
async def test_a_failure_the_database_missed_is_stored_after_the_next_scan(db, brand, clock):
    blocked = ProviderError("CONTENT_POLICY", "Google blocked this prompt.")
    omni = FakeOmni([Interaction("failed", blocked)])
    omni.on_get = lambda _id: _database_down(db, clock)
    background = FakeBackground()
    started = await _start(db, brand, omni, clock, background)
    await background.run_all()
    omni.on_get = lambda _id: None
    _database_up(db)

    await _scan(db, omni, clock)

    row = generations.get_generation(db, brand, started["id"], clock=clock)
    assert (row["status"], row["error_code"]) == ("failed", "CONTENT_POLICY")


@pytest.mark.asyncio
async def test_a_timeout_the_database_missed_is_stored_and_cancelled_after_the_next_scan(
    db, brand, clock
):
    omni = FakeOmni([RUNNING])
    background = FakeBackground()
    started = await _start(db, brand, omni, clock, background)
    omni.on_get = lambda _id: _database_down(db, clock)
    await background.run_all()
    assert omni.cancel_requests == []
    omni.on_get = lambda _id: None
    _database_up(db)

    await _scan(db, omni, clock)

    row = generations.get_generation(db, brand, started["id"], clock=clock)
    assert (row["status"], row["error_code"]) == ("failed", "TIMEOUT")
    assert omni.cancel_requests == ["int_1"]


@pytest.mark.asyncio
async def test_a_clip_the_database_missed_is_stored_after_the_next_scan(db, brand, clock):
    omni = FakeOmni([DONE], clip=mp4())
    omni.on_download = lambda _id: _database_down(db, clock)
    background = FakeBackground()
    started = await _start(db, brand, omni, clock, background)
    await background.run_all()
    omni.on_download = lambda _id: None
    _database_up(db)

    await _scan(db, omni, clock)

    row = generations.get_generation(db, brand, started["id"], clock=clock)
    assert (row["status"], row["error_code"]) == ("succeeded", None)
    assert set(db.videos) == {row["video_path"], row["poster_path"]}


@pytest.mark.asyncio
async def test_one_failed_call_while_storing_a_timeout_does_not_hide_it(db, brand, clock):
    omni = FakeOmni([RUNNING] * 121 + [DONE], clip=mp4())
    background = FakeBackground()
    started = await _start(db, brand, omni, clock, background)
    omni.on_get = lambda _id: fail_next_call(db, "update", "generations")
    await background.run_all()

    await _scan(db, omni, clock)

    # Google finished it after all, and this Generation was never reported as failed.
    row = generations.get_generation(db, brand, started["id"], clock=clock)
    assert (row["status"], row["error_code"]) == ("succeeded", None)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("op", "name"),
    [("select", "provider_keys"), ("rpc", "read_vault_secret"), ("select", "brands")],
)
async def test_a_passing_error_while_resuming_leaves_the_video_for_the_next_scan(
    db, brand, clock, op, name
):
    omni = FakeOmni([DONE], clip=mp4())
    started = await _start_then_restart(db, brand, omni, clock)

    fail_next_call(db, op, name)
    await _scan(db, omni, clock)
    assert _read_both_ways(db, brand, started) == [("processing", None)] * 2

    await _scan(db, omni, clock)
    assert _read_both_ways(db, brand, started) == [("succeeded", None)] * 2


# The timer in a running app


@pytest.fixture
def no_waiting(monkeypatch):
    """For tests that run the app, whose timer goes by the real clock."""
    monkeypatch.setattr(generations, "SCAN_SECONDS", 0.01)
    monkeypatch.setattr(generations, "VIDEO_POLL_SECONDS", 0)


async def _eventually(condition) -> None:
    async with asyncio.timeout(10):
        while not condition():
            await asyncio.sleep(0.01)


def _basar(db, omni):
    """A running Basar on the test database, with `omni` as Google."""
    return running_app(
        db, keep_scanning=lambda: generations.keep_scanning_generations(db, omni=omni)
    )


@pytest.mark.asyncio
@pytest.mark.usefixtures("no_waiting")
async def test_a_video_accepted_after_a_new_basar_started_is_still_collected(db, brand, clock):
    # A deploy: the old container saves the interaction id after the new one has looked.
    omni = FakeOmni([RUNNING, DONE], clip=mp4())
    scans = []
    db.on_call = lambda op, name: scans.append(name) if op == "select" else None

    async with _basar(db, omni):
        await _eventually(lambda: "generations" in scans)
        started = await _start_then_restart(db, brand, omni, clock)
        await _eventually(lambda: db.rows("generations")[0]["status"] != "processing")

    row = generations.get_generation(db, brand, started["id"])
    assert (row["status"], len(omni.requests)) == ("succeeded", 1)


@pytest.mark.asyncio
@pytest.mark.usefixtures("no_waiting")
async def test_the_timer_goes_on_after_a_scan_that_could_not_reach_the_database(
    db, brand, clock
):
    omni = FakeOmni([DONE], clip=mp4())
    await _start_then_restart(db, brand, omni, clock)
    refused = []

    def refuse(_op, name):
        refused.append(name)
        raise httpx.ConnectError("Connection refused")

    db.on_call = refuse
    async with _basar(db, omni):
        await _eventually(lambda: len(refused) >= 2)
        _database_up(db)
        await _eventually(lambda: db.rows("generations")[0]["status"] == "succeeded")


@pytest.mark.asyncio
@pytest.mark.usefixtures("no_waiting")
async def test_the_timer_stops_with_the_app(db):
    scans = []
    db.on_call = lambda _op, name: scans.append(name)
    async with _basar(db, FakeOmni()):
        await _eventually(lambda: scans)

    await asyncio.sleep(0.05)
    seen = len(scans)
    await asyncio.sleep(0.05)
    assert len(scans) == seen


# Two pollers on one video, such as an old and a new container during a deploy


async def _two_pollers(db, brand, omni, clock) -> tuple[FakeBackground, FakeBackground]:
    """Two resumed copies of the work on one video, neither of them run yet."""
    await _start_then_restart(db, brand, omni, clock)
    first, second = FakeBackground(), FakeBackground()
    await _scan(db, omni, clock, first)
    await _scan(db, omni, clock, second)
    return first, second


@pytest.mark.asyncio
@pytest.mark.parametrize("late_copy", ["works", "fails"])
async def test_a_second_poller_leaves_a_finished_video_alone(db, brand, clock, late_copy):
    omni = FakeOmni([DONE], clip=mp4())
    first, second = await _two_pollers(db, brand, omni, clock)
    await first.run_all()
    [finished], files = [dict(r) for r in db.rows("generations")], dict(db.videos)
    assert finished["status"] == "succeeded"

    if late_copy == "fails":
        db.refused_upload = ".mp4"
    await second.run_all()

    assert db.rows("generations") == [finished]
    assert db.videos == files


@pytest.mark.asyncio
async def test_a_second_poller_keeps_the_reason_a_video_failed(db, brand, clock):
    # The second poller sees the interaction the first one cancelled.
    omni = FakeOmni([RUNNING])
    first, second = await _two_pollers(db, brand, omni, clock)
    await first.run_all()
    [failed] = [dict(r) for r in db.rows("generations")]
    assert failed["error_code"] == "TIMEOUT"

    await second.run_all()

    assert db.rows("generations") == [failed]


@pytest.mark.asyncio
async def test_two_pollers_at_the_same_time_finish_a_video_once(db, brand, clock):
    omni = FakeOmni([RUNNING, RUNNING, DONE], clip=mp4())
    first, second = await _two_pollers(db, brand, omni, clock)

    await asyncio.gather(first.run_all(), second.run_all())

    [row] = db.rows("generations")
    assert (row["status"], row["error_code"]) == ("succeeded", None)
    assert set(db.videos) == {row["video_path"], row["poster_path"]}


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


@pytest.mark.asyncio
async def test_a_scan_fails_stuck_generations_of_every_brand(db, brand, clock):
    bobs = db.add_brand("user-bob", "Bobs")
    stuck = {
        _unfinished(db, brand, created_at=ago(seconds=310), sent_at=ago(seconds=305))["id"],
        db.add_generation(
            bobs["id"], status="processing", image_path=None, completed_at=None,
            created_at=ago(seconds=245),
        )["id"],
    }
    _unfinished(db, brand, created_at=ago(seconds=310), sent_at=ago(seconds=290))
    db.add_generation(
        bobs["id"], status="pending", image_path=None, completed_at=None, created_at=ago(seconds=9)
    )

    await _scan(db, FakeOmni(), clock)

    failed = {r["id"]: r["error_code"] for r in db.rows("generations") if r["status"] == "failed"}
    assert failed == dict.fromkeys(stuck, "INTERRUPTED")


def _accept_after_the_next_read(db, monkeypatch) -> None:
    """Google accepts the one video as int_1 right after it is next read."""
    table = db.table

    def next_read(name):
        monkeypatch.setattr(db, "table", accept_first)
        return table(name)

    def accept_first(name):
        monkeypatch.setattr(db, "table", table)
        db.rows("generations")[0]["provider_request_id"] = "int_1"
        return table(name)

    monkeypatch.setattr(db, "table", next_read)


def test_a_video_google_accepts_while_it_is_being_read_is_not_interrupted(
    db, brand, monkeypatch
):
    video = _unfinished(db, brand, created_at=ago(seconds=310), sent_at=ago(seconds=305))
    _accept_after_the_next_read(db, monkeypatch)

    assert generations.get_generation(db, brand, video["id"])["status"] == "processing"


# Deleting a video while Google makes it


async def _delete(db, brand, row, omni) -> None:
    background = FakeBackground()
    await generations.delete_generation(
        db, brand, row["id"], omni=omni, run_in_background=background
    )
    assert db.rows("generations") == []
    await background.run_all()


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel", ["works", "fails"])
async def test_deleting_a_running_video_asks_google_to_stop_it(db, brand, clock, cancel):
    omni = FakeOmni([RUNNING])
    if cancel == "fails":
        omni.cancel_error = UNREACHABLE
    video = await _start_then_restart(db, brand, omni, clock)

    await _delete(db, brand, video, omni)

    assert omni.cancel_requests == ["int_1"]


@pytest.mark.asyncio
async def test_a_running_video_can_be_deleted_without_a_provider_key(db, brand, clock):
    omni = FakeOmni([RUNNING])
    video = await _start_then_restart(db, brand, omni, clock)
    db.rows("provider_keys").clear()

    await _delete(db, brand, video, omni)

    assert omni.cancel_requests == []


@pytest.mark.asyncio
async def test_deleting_a_finished_video_cancels_nothing(db, brand, clock):
    omni = FakeOmni([DONE], clip=mp4())
    video = await _run(db, brand, omni, clock)

    await _delete(db, brand, video, omni)

    assert omni.cancel_requests == []


@pytest.mark.asyncio
async def test_a_video_deleted_before_google_accepts_it_is_cancelled_once_accepted(
    db, brand, clock
):
    omni = FakeOmni([RUNNING])

    async def delete_meanwhile():
        [video] = db.rows("generations")
        await _delete(db, brand, video, omni)
        assert omni.cancel_requests == []

    omni.on_create = delete_meanwhile
    background = FakeBackground()
    await _start(db, brand, omni, clock, background)

    await background.run_all()

    assert omni.cancel_requests == ["int_1"]
    assert db.rows("generations") == []


@pytest.mark.asyncio
async def test_a_video_that_finishes_while_it_is_being_deleted_leaves_no_files(db, brand, clock):
    omni = FakeOmni([DONE], clip=mp4())
    running = FakeBackground()
    video = await _start(db, brand, omni, clock, running)
    finish_during_delete(db, running)

    await _delete(db, brand, video, omni)

    assert running.queued == []
    assert db.videos == {}


@pytest.mark.asyncio
async def test_a_video_google_accepts_while_it_is_being_deleted_is_cancelled(
    db, brand, clock, monkeypatch
):
    omni = FakeOmni([RUNNING])
    video = await _start_then_restart(db, brand, omni, clock)
    db.rows("generations")[0]["provider_request_id"] = None
    _accept_after_the_next_read(db, monkeypatch)

    await _delete(db, brand, video, omni)

    assert omni.cancel_requests == ["int_1"]


# The slots running videos hold


async def _start_another(db, brand, kind) -> dict:
    background = FakeBackground()
    if kind == "video":
        row = await _start(db, brand, FakeOmni(), FakeClock(), background)
    else:
        db.add_active_key(brand.id, "openai")
        row = await generations.start_generation(
            db,
            brand,
            {"prompt": "A cosy café", "provider": "openai", "platform_preset": "instagram_post"},
            run_in_background=background,
        )
    background.queued.pop().close()
    return row


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["image", "video"])
@pytest.mark.parametrize(
    "running",
    [
        {"created_at": ago(minutes=12), "sent_at": ago(minutes=9), "provider_request_id": "int_1"},
        {"created_at": ago(minutes=9), "status": "pending"},
    ],
    ids=["sent 9 minutes ago", "not sent yet"],
)
async def test_a_running_video_holds_its_slot_for_10_minutes(db, brand, running, kind):
    for _ in range(3):
        _unfinished(db, brand, **running)

    with pytest.raises(GenerationLimitReachedError):
        await _start_another(db, brand, kind)

    assert len(db.rows("generations")) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["image", "video"])
@pytest.mark.parametrize(
    "ended",
    [
        {"sent_at": ago(minutes=11), "provider_request_id": "int_1"},
        {"sent_at": ago(minutes=5), "status": "failed", "error_code": "CONTENT_POLICY"},
    ],
    ids=["sent 11 minutes ago", "finished"],
)
async def test_a_video_frees_its_slot_when_done_or_after_10_minutes(db, brand, ended, kind):
    for _ in range(3):
        _unfinished(db, brand, created_at=ago(minutes=12), **ended)

    assert (await _start_another(db, brand, kind))["status"] == "pending"
