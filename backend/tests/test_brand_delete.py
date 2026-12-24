"""Deleting a Brand through the API: nothing of it stays public, and Google stops its videos."""

import asyncio
from types import SimpleNamespace

import httpx
import pytest

from app.core import vault
from app.core.auth import User, get_current_user
from app.main import create_app
from app.routers import brands as brand_routes
from app.routers import service_adapter
from app.services import brands, generations
from app.services.providers.gemini_omni import Interaction
from tests.fakes import (
    FakeBackground,
    FakeOmni,
    FakeSupabase,
    finish_during_delete,
    mp4,
)

ALICE = User(id="user-alice", email="alice@example.com")


@pytest.fixture
def db():
    return FakeSupabase()


@pytest.fixture
def brand(db):
    """A Brand with a Logo and a Gemini key."""
    row = db.add_brand(ALICE.id, "Acme", logo_path="brands/acme/logo.png")
    db.objects[row["logo_path"]] = b"logo"
    db.add_active_key(row["id"], "gemini", secret="gemini-key")
    return brands.get_owned_brand(db, ALICE, row["id"])


@pytest.fixture
def google(monkeypatch):
    """The requests the app sends to Google, each answered with `google.status`."""

    google = SimpleNamespace(status=200, requests=[])

    def answer(request: httpx.Request) -> httpx.Response:
        google.requests.append(
            (request.method, request.url.path, request.headers["x-goog-api-key"])
        )
        return httpx.Response(google.status, json={})

    monkeypatch.setattr(generations._omni, "_transport", httpx.MockTransport(answer))
    return google


@pytest.fixture
def delete(db, monkeypatch):
    """Deletes a Brand as Alice, and waits for what the app then does in the background."""
    for module in (brand_routes, service_adapter, vault):
        monkeypatch.setattr(module, "get_service_client", lambda: db)
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: ALICE

    async def delete(brand) -> int:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            response = await http.request(
                "DELETE", f"/brands/{brand.id}", json={"confirm_name": brand.name}
            )
        await asyncio.gather(*generations._background_tasks)
        return response.status_code

    return delete


def _add_video(db, brand_id: str, **overrides) -> dict:
    video = db.add_generation(
        brand_id,
        **{
            "kind": "video",
            "provider": "gemini",
            "platform_preset": "instagram_reel",
            "status": "processing",
            "image_path": None,
            "completed_at": None,
            **overrides,
        },
    )
    for path in (video["video_path"], video["poster_path"]):
        if path:
            db.videos[path] = b"file"
    return video


def _add_finished_video(db, brand_id: str) -> dict:
    folder = f"brands/{brand_id}/generations/v1"
    return _add_video(
        db, brand_id,
        id="v1", status="succeeded", provider_request_id="int_done",
        video_path=f"{folder}.mp4", poster_path=f"{folder}.jpg",
    )


@pytest.mark.asyncio
async def test_everything_the_brand_stored_is_removed_and_other_brands_keep_theirs(
    db, brand, delete, google
):
    other = db.add_brand(ALICE.id, "Other")
    kept = db.add_generation(other["id"])
    other_key = db.add_active_key(other["id"], "gemini")
    db.add_generation(brand.id)
    _add_finished_video(db, brand.id)

    assert await delete(brand) == 204

    assert [row["id"] for row in db.rows("brands")] == [other["id"]]
    assert [row["id"] for row in db.rows("generations")] == [kept["id"]]
    assert set(db.objects) == {kept["image_path"]}
    assert db.videos == {}
    assert set(db.secrets) == {other_key["vault_secret_id"]}
    assert google.requests == []


@pytest.mark.asyncio
async def test_files_are_removed_before_the_rows_that_name_them(db, brand, delete, google):
    db.add_generation(brand.id)
    _add_finished_video(db, brand.id)
    left = []

    def note_files(op, name):
        if (op, name) == ("delete", "generations"):
            left.append([path for path in (*db.objects, *db.videos) if "/generations/" in path])

    db.on_call = note_files

    assert await delete(brand) == 204

    assert left == [[]]


@pytest.mark.asyncio
async def test_a_video_that_finishes_while_its_brand_is_deleted_leaves_no_files(
    db, brand, delete, google
):
    running = FakeBackground()
    await generations.start_video_generation(
        db,
        brand,
        {"prompt": "A cosy café at dawn", "platform_preset": "instagram_reel"},
        omni=FakeOmni([Interaction("completed")], clip=mp4()),
        run_in_background=running,
    )
    finish_during_delete(db, running)

    assert await delete(brand) == 204

    assert running.queued == []
    assert db.videos == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [200, 500], ids=["Google agrees", "Google fails"])
async def test_google_is_asked_to_stop_the_brands_running_videos(
    db, brand, delete, google, status
):
    google.status = status
    other = db.add_brand(ALICE.id, "Other")
    _add_video(db, other["id"], provider_request_id="int_other")
    _add_finished_video(db, brand.id)
    _add_video(db, brand.id)
    _add_video(db, brand.id, provider_request_id="int_1")
    _add_video(db, brand.id, provider_request_id="int_2")

    assert await delete(brand) == 204

    assert sorted(google.requests) == [
        ("POST", f"/v1beta/interactions/{interaction_id}/cancel", "gemini-key")
        for interaction_id in ("int_1", "int_2")
    ]


@pytest.mark.asyncio
async def test_a_brand_with_a_running_video_and_no_key_can_be_deleted(db, brand, delete, google):
    _add_video(db, brand.id, provider_request_id="int_1")
    db.rows("provider_keys").clear()

    assert await delete(brand) == 204

    assert db.rows("brands") == []
    assert google.requests == []


@pytest.mark.asyncio
async def test_a_brand_whose_files_cannot_be_removed_is_deleted_anyway(db, brand, delete):
    db.add_generation(brand.id)
    db.storage_error = httpx.ReadError("Connection reset by peer")

    assert await delete(brand) == 204

    assert db.rows("brands") == []
