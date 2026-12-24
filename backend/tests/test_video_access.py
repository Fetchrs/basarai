"""What Basar remembers about a Gemini Provider Key that can't make videos."""

import pytest
from fastapi.testclient import TestClient

from app.core import vault
from app.core.auth import User, get_current_user
from app.main import create_app
from app.routers import keys
from app.services import brands, generations
from app.services.error_mapping import VIDEO_ERROR_MESSAGES
from app.services.errors import NoVideoAccessError
from app.services.providers.base import ProviderError
from app.services.providers.gemini_omni import Interaction
from tests.fakes import FakeBackground, FakeOmni, FakeSupabase, ago, mp4

ALICE = User(id="user-alice", email="alice@example.com")
NO_ACCESS = ProviderError("VIDEO_NOT_AVAILABLE", VIDEO_ERROR_MESSAGES["VIDEO_NOT_AVAILABLE"])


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


def _start(db, brand, omni, background):
    return generations.start_video_generation(
        db,
        brand,
        {"prompt": "A cosy café at dawn", "platform_preset": "instagram_reel"},
        omni=omni,
        run_in_background=background,
    )


async def _run(db, brand, omni) -> dict:
    background = FakeBackground()
    started = await _start(db, brand, omni, background)
    await background.run_all()
    return generations.get_generation(db, brand, started["id"])


def _flagged(db) -> dict[str, bool]:
    return {row["id"]: row["no_video_access_at"] is not None for row in db.rows("provider_keys")}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "omni",
    [
        FakeOmni(create_error=NO_ACCESS),
        FakeOmni([Interaction("in_progress"), Interaction("failed", NO_ACCESS)]),
    ],
    ids=["refused at once", "failed while running"],
)
async def test_a_failure_for_no_video_access_flags_the_gemini_key(db, brand, key, omni):
    openai_key = db.add_active_key(brand.id, "openai")

    row = await _run(db, brand, omni)

    assert (row["status"], row["error_code"], row["error_message"]) == (
        "failed", NO_ACCESS.code, NO_ACCESS.user_message,
    )
    assert _flagged(db) == {key["id"]: True, openai_key["id"]: False}


@pytest.mark.asyncio
@pytest.mark.parametrize("code", ["RATE_LIMITED", "CONTENT_POLICY", "INVALID_KEY", "MODEL_RETIRED"])
async def test_no_other_failure_flags_the_key(db, brand, key, code):
    row = await _run(db, brand, FakeOmni(create_error=ProviderError(code, "No.")))

    assert row["error_code"] == code
    assert _flagged(db) == {key["id"]: False}


@pytest.mark.asyncio
async def test_a_key_added_while_the_video_ran_is_not_flagged(db, brand, key):
    omni = FakeOmni([Interaction("failed", NO_ACCESS)])
    replacement = []

    def replace_the_key(_interaction_id):
        db.rows("provider_keys")[0]["is_active"] = False
        replacement.append(db.add_active_key(brand.id, "gemini"))

    omni.on_get = replace_the_key
    await _run(db, brand, omni)

    assert _flagged(db)[replacement[0]["id"]] is False


@pytest.mark.asyncio
async def test_a_flagged_key_is_refused_before_anything_is_stored(db, brand, key):
    db.rows("provider_keys")[0]["no_video_access_at"] = ago(days=1)
    background = FakeBackground()

    with pytest.raises(NoVideoAccessError, match="Turn on billing") as raised:
        await _start(db, brand, FakeOmni(), background)

    assert raised.value.code == "VIDEO_NOT_AVAILABLE"
    assert db.rows("generations") == []
    assert background.queued == []


@pytest.fixture
def api(db, monkeypatch):
    """The Keys API as Alice, on the fake database, with a Provider that accepts every key."""

    async def accepted(_provider, _key):
        return True, None

    monkeypatch.setattr(keys, "get_service_client", lambda: db)
    monkeypatch.setattr(vault, "get_service_client", lambda: db)
    monkeypatch.setattr(keys, "validate_provider_key", accepted)
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: ALICE
    return TestClient(app)


def _no_video_access_at(api, brand) -> dict[str, str | None]:
    listed = api.get(f"/brands/{brand.id}/keys").json()
    return {key["id"]: key["no_video_access_at"] for key in listed}


@pytest.mark.asyncio
async def test_check_again_clears_the_flag_and_the_next_video_runs(db, brand, key, api):
    await _run(db, brand, FakeOmni(create_error=NO_ACCESS))
    assert _no_video_access_at(api, brand)[key["id"]] is not None

    response = api.post(f"/brands/{brand.id}/keys/{key['id']}/check-video-access-again")

    assert (response.status_code, response.json()["no_video_access_at"]) == (200, None)
    assert _no_video_access_at(api, brand) == {key["id"]: None}
    row = await _run(db, brand, FakeOmni([Interaction("completed")], clip=mp4()))
    assert row["status"] == "succeeded"


@pytest.mark.asyncio
async def test_replacing_a_flagged_key_starts_fresh(db, brand, key, api):
    await _run(db, brand, FakeOmni(create_error=NO_ACCESS))

    added = api.post(f"/brands/{brand.id}/keys", json={"provider": "gemini", "key": "paid-key"})

    assert (added.status_code, added.json()["no_video_access_at"]) == (201, None)
    row = await _run(db, brand, FakeOmni([Interaction("completed")], clip=mp4()))
    assert row["status"] == "succeeded"


def test_check_again_on_another_users_key_is_not_found(db, api):
    theirs = db.add_brand("user-bob", "Bobs")
    flagged = db.add_active_key(theirs["id"], "gemini")
    db.rows("provider_keys")[0]["no_video_access_at"] = ago(days=1)

    response = api.post(f"/brands/{theirs['id']}/keys/{flagged['id']}/check-video-access-again")

    assert response.status_code == 404
    assert _flagged(db) == {flagged["id"]: True}
