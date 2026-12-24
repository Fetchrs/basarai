"""How a video uses the Brand's Logo: stamped on, shown to the model, both, or not at all."""

import pytest

from app.core.auth import User
from app.services import brands, generations
from app.services.errors import LogoRequiredError
from tests.fakes import FakeBackground, FakeOmni, FakeSupabase, png

ALICE = User(id="user-alice", email="alice@example.com")
LOGO = png(120, 60, "lime")


@pytest.fixture(autouse=True)
def no_waiting_between_polls(monkeypatch):
    monkeypatch.setattr(generations, "VIDEO_POLL_SECONDS", 0)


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


async def _start(db, brand, logo_mode: str, omni=None, background=None) -> dict:
    return await generations.start_video_generation(
        db,
        brand,
        {
            "prompt": "A cosy café at dawn",
            "platform_preset": "instagram_reel",
            "logo_mode": logo_mode,
        },
        omni=omni or FakeOmni(),
        run_in_background=background or FakeBackground(),
    )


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
