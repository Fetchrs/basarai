import base64
import json
import os
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest

os.environ.setdefault("SUPABASE_URL", "http://127.0.0.1:54321")
os.environ.setdefault("SUPABASE_SECRET_KEY", "test-secret-key")

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.auth import User, get_current_user
from app.main import create_app
from app.routers import generations
from app.routers.generations import (
    PROMPT_EXCERPT_LENGTH,
    _build_detail_response,
    _build_history_item,
    _build_prompt_excerpt,
    _build_public_image_url,
    _build_response,
    _decode_cursor,
    _encode_cursor,
)
from app.services.brands import OwnedBrand
from tests.fakes import FakeStorageError, FakeSupabase


@pytest.mark.parametrize(
    ("prompt", "expected_unchanged"),
    [
        ("hello", True),
        ("x", True),
    ],
)
def test_prompt_excerpt_shorter_than_limit_unchanged(prompt, expected_unchanged):
    result = _build_prompt_excerpt(prompt)
    assert (result == prompt) == expected_unchanged


def test_prompt_excerpt_exact_limit_unchanged():
    prompt = "x" * PROMPT_EXCERPT_LENGTH
    assert _build_prompt_excerpt(prompt) == prompt


def test_prompt_excerpt_over_limit_truncated_with_ellipsis():
    excerpt = _build_prompt_excerpt("a" * 200)
    assert len(excerpt) == PROMPT_EXCERPT_LENGTH
    assert excerpt.endswith("…")


def test_prompt_excerpt_trims_trailing_whitespace_before_ellipsis():
    prompt = "a" * 119 + "   b"
    excerpt = _build_prompt_excerpt(prompt)
    assert len(excerpt) == PROMPT_EXCERPT_LENGTH
    assert excerpt.endswith("…")


@pytest.mark.parametrize(
    ("image_path", "expected"),
    [
        ("brands/abc/generations/123.png", str),
        (None, type(None)),
        ("", type(None)),
    ],
)
def test_public_image_url_from_path(image_path, expected):
    result = _build_public_image_url(image_path)
    assert isinstance(result, expected)
    if expected is str:
        assert "brand-assets/brands/abc/generations/123.png" in result


def test_cursor_round_trip_preserves_values():
    created_at = "2026-06-07T12:30:00Z"
    row_id = "00000000-0000-0000-0000-000000000001"
    decoded_at, decoded_id = _decode_cursor(_encode_cursor(created_at, row_id))
    assert decoded_at == "2026-06-07T12:30:00+00:00"
    assert decoded_id == row_id


@pytest.mark.parametrize(
    ("label", "bad_cursor"),
    [
        ("bad_base64", "not-valid-base64!!!"),
        ("missing_keys", base64.urlsafe_b64encode(json.dumps({"wrong": 1}).encode()).decode()),
        ("not_json", base64.urlsafe_b64encode(b"not json").decode()),
        ("non_string_created_at", base64.urlsafe_b64encode(json.dumps({"c": 1, "i": "00000000-0000-0000-0000-000000000001"}).encode()).decode()),
        ("non_string_id", base64.urlsafe_b64encode(json.dumps({"c": "2026-06-07T12:30:00Z", "i": 1}).encode()).decode()),
        ("invalid_datetime", base64.urlsafe_b64encode(json.dumps({"c": "not-a-date", "i": "00000000-0000-0000-0000-000000000001"}).encode()).decode()),
        ("invalid_uuid", base64.urlsafe_b64encode(json.dumps({"c": "2026-06-07T12:30:00Z", "i": "not-a-uuid"}).encode()).decode()),
    ],
)
def test_decode_malformed_cursor_returns_400(label, bad_cursor):
    with pytest.raises(HTTPException) as exc_info:
        _decode_cursor(bad_cursor)
    assert exc_info.value.status_code == 400


def _sample_row(**overrides):
    base = {
        "brand_id": "10000000-0000-0000-0000-000000000001",
        "id": "00000000-0000-0000-0000-000000000001",
        "kind": "image",
        "prompt": "A modern minimal office with natural light and desk plants",
        "provider": "openai",
        "model": "gpt-image-2",
        "platform_preset": "instagram_post",
        "width": 1080,
        "height": 1080,
        "logo_mode": "none",
        "status": "succeeded",
        "image_path": "brands/aaa/generations/00000000-0000-0000-0000-000000000001.png",
        "video_path": None,
        "poster_path": None,
        "start_image_generation_id": None,
        "length_seconds": None,
        "cost_estimate_usd": None,
        "warnings": [],
        "error_code": None,
        "error_message": None,
        "created_at": "2026-06-07T12:30:00Z",
        "sent_at": None,
        "completed_at": "2026-06-07T12:30:15Z",
        "provider_request_id": "req_abc",
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    "build",
    [
        lambda row: _build_history_item(row, "Test Brand"),
        lambda row: _build_response(row, "Test Brand"),
        lambda row: _build_detail_response(row, "Test Brand"),
    ],
    ids=["history", "generate", "detail"],
)
def test_every_web_response_says_an_image_generation_is_an_image(build):
    response = build(_sample_row()).model_dump(mode="json")
    assert response["kind"] == "image"
    assert response["video_url"] is None
    assert response["cost_estimate_usd"] is None


def test_a_finished_video_has_its_url_length_cost_estimate_and_an_mp4_filename():
    row = _sample_row(
        kind="video",
        provider="gemini",
        model="gemini-omni-1.2-flash",
        platform_preset="instagram_reel",
        width=720,
        height=1280,
        image_path=None,
        video_path="brands/aaa/generations/1.mp4",
        poster_path="brands/aaa/generations/1.jpg",
        length_seconds=8,
        cost_estimate_usd=0.56,
    )

    detail = _build_detail_response(row, "Test Brand").model_dump(mode="json")

    assert detail["video_url"].endswith("/brand-videos/brands/aaa/generations/1.mp4")
    assert detail["image_url"] is None
    assert (detail["length_seconds"], detail["cost_estimate_usd"]) == (8, 0.56)
    assert detail["download_filename"] == "test-brand-instagram_reel-20260607-123015.mp4"


@pytest.mark.parametrize(
    "build",
    [_build_history_item, _build_response, _build_detail_response],
    ids=["history", "generate", "detail"],
)
def test_every_web_response_has_a_videos_poster_start_image_warnings_and_mp4_filename(build):
    row = _sample_row(
        kind="video",
        provider="gemini",
        platform_preset="instagram_reel",
        image_path=None,
        video_path="brands/aaa/generations/1.mp4",
        poster_path="brands/aaa/generations/1.jpg",
        start_image_generation_id="00000000-0000-0000-0000-000000000009",
        length_seconds=8,
        cost_estimate_usd=0.56,
        warnings=["The Start Image is 1:1, so Google will center-crop it to 9:16."],
    )

    response = build(row, "Test Brand").model_dump(mode="json")

    assert response["poster_url"].endswith("/brand-videos/brands/aaa/generations/1.jpg")
    assert response["start_image_generation_id"] == "00000000-0000-0000-0000-000000000009"
    assert response["warnings"] == row["warnings"]
    assert response["download_filename"] == "test-brand-instagram_reel-20260607-123015.mp4"


def test_history_route_filters_by_kind_and_counts_both(monkeypatch):
    db = FakeSupabase()
    brand = db.add_brand("user-1", "Test Brand")
    db.add_generation(brand["id"], platform_preset="instagram_post")
    db.add_generation(brand["id"], platform_preset="instagram_story")
    video = db.add_generation(
        brand["id"],
        kind="video",
        provider="gemini",
        platform_preset="instagram_reel",
        image_path=None,
        video_path="clip.mp4",
        poster_path="clip.jpg",
        length_seconds=8,
        cost_estimate_usd=0.56,
    )
    monkeypatch.setattr(generations, "get_service_client", lambda: db)
    monkeypatch.setattr(
        generations, "_get_brand_or_404", lambda brand_id, user: OwnedBrand.from_row(brand)
    )
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: User(id="user-1", email="")
    url = f"/brands/{brand['id']}/generations"

    videos = TestClient(app).get(url, params={"kind": "video"}).json()
    posts = TestClient(app).get(url, params={"platform_preset": "instagram_post"}).json()

    assert [item["id"] for item in videos["items"]] == [video["id"]]
    assert videos["counts"] == {"image": 2, "video": 1}
    assert posts["counts"] == {"image": 1, "video": 0}


def test_generation_options_list_preset_kinds_and_priced_video_lengths():
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: User(id="user-1", email="")

    options = TestClient(app).get("/generation-options").json()

    presets = {preset["id"]: preset for preset in options["platform_presets"]}
    kinds = [preset["kind"] for preset in presets.values()]
    assert (kinds.count("image"), kinds.count("video")) == (13, 9)
    assert presets["instagram_story"]["kind"] == "image"
    assert presets["youtube_video"]["kind"] == "video"
    assert options["video_lengths"] == [
        {"seconds": 4, "cost_estimate_usd": 0.28},
        {"seconds": 8, "cost_estimate_usd": 0.56},
        {"seconds": 12, "cost_estimate_usd": 0.83},
    ]


def test_generation_options_need_a_signed_in_user():
    assert TestClient(create_app()).get("/generation-options").status_code in (401, 403)


def test_web_generate_refuses_a_video_preset():
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: User(id="user-1", email="")

    response = TestClient(app).post(
        "/brands/10000000-0000-0000-0000-000000000001/generate",
        json={"prompt": "A cosy café", "provider": "openai", "platform_preset": "youtube_video"},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_web_generate_video_refuses_an_image_preset():
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: User(id="user-1", email="")

    response = TestClient(app).post(
        "/brands/10000000-0000-0000-0000-000000000001/generate-video",
        json={"prompt": "A cosy café", "platform_preset": "youtube_thumbnail"},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_build_history_item_succeeded_has_image_no_error():
    item = _build_history_item(_sample_row(), "Test Brand")
    assert item.image_url is not None
    assert item.error_message is None
    assert len(item.prompt_excerpt) <= PROMPT_EXCERPT_LENGTH


def test_build_history_item_failed_exposes_error_message():
    item = _build_history_item(_sample_row(
        status="failed",
        image_path=None,
        error_code="RATE_LIMIT",
        error_message="Rate limit exceeded",
    ), "Test Brand")
    assert item.image_url is None
    assert item.error_message == "Rate limit exceeded"


def test_build_history_item_missing_image_path_yields_null_url():
    assert _build_history_item(_sample_row(image_path=None), "Test Brand").image_url is None


def test_build_detail_response_succeeded_has_download_filename():
    detail = _build_detail_response(_sample_row(), "Test Brand")
    assert detail.image_url is not None
    assert detail.download_filename is not None
    assert detail.download_filename.endswith(".png")
    assert detail.provider_request_id == "req_abc"


def test_build_detail_response_failed_has_no_download():
    detail = _build_detail_response(_sample_row(
        status="failed",
        image_path=None,
        error_code="INTERNAL_ERROR",
        error_message="Something went wrong",
        completed_at="2026-06-07T12:30:05Z",
    ), "Test Brand")
    assert detail.image_url is None
    assert detail.download_filename is None
    assert detail.error_code == "INTERNAL_ERROR"


def test_build_detail_response_without_completed_at_omits_filename():
    assert _build_detail_response(_sample_row(completed_at=None), "Test Brand").download_filename is None


def test_build_detail_response_never_exposes_image_path():
    detail = _build_detail_response(_sample_row(), "Test Brand")
    assert not hasattr(detail, "image_path") or detail.model_fields.get("image_path") is None


def test_build_history_item_never_exposes_image_path():
    item = _build_history_item(_sample_row(), "Test Brand")
    assert "image_path" not in item.model_fields_set
    assert not hasattr(item, "image_path") or getattr(item, "image_path", None) is None


def test_build_detail_response_failed_with_missing_image():
    detail = _build_detail_response(_sample_row(
        status="failed",
        image_path=None,
        error_code="RATE_LIMIT",
        error_message="Rate limit exceeded",
        completed_at="2026-06-07T12:30:05Z",
    ), "Brand")
    assert detail.image_url is None
    assert detail.download_filename is None
    assert detail.error_code == "RATE_LIMIT"
    assert detail.error_message == "Rate limit exceeded"


class FakeStorageBucket:
    def __init__(self, fake_client):
        self.fake_client = fake_client

    def remove(self, paths):
        self.fake_client.storage_remove_calls.append(paths)
        if self.fake_client.storage_error is not None:
            raise self.fake_client.storage_error
        return [{"name": path} for path in paths]


class FakeStorage:
    def __init__(self, fake_client):
        self.fake_client = fake_client

    def from_(self, bucket_name):
        self.fake_client.storage_bucket_names.append(bucket_name)
        return FakeStorageBucket(self.fake_client)


class FakeQuery:
    def __init__(self, fake_client, table_name):
        self.fake_client = fake_client
        self.table_name = table_name
        self.operation = None
        self.filters = {}

    def select(self, _columns):
        self.operation = "select"
        return self

    def delete(self):
        self.operation = "delete"
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def maybe_single(self):
        return self

    def execute(self):
        if self.table_name != "generations":
            return SimpleNamespace(data=None)
        if self.operation == "select":
            return SimpleNamespace(data=self.fake_client.generation_row)
        if self.operation == "delete":
            self.fake_client.deleted_generation_filters = self.filters
            self.fake_client.removes_before_delete = len(self.fake_client.storage_remove_calls)
            return SimpleNamespace(data=[])
        return SimpleNamespace(data=None)


class FakeSupabaseClient:
    def __init__(self, generation_row, storage_error=None):
        self.generation_row = generation_row
        self.storage_error = storage_error
        self.storage = FakeStorage(self)
        self.storage_bucket_names = []
        self.storage_remove_calls = []
        self.deleted_generation_filters = None
        self.removes_before_delete = None

    def table(self, table_name):
        return FakeQuery(self, table_name)


def _test_brand(brand_id) -> OwnedBrand:
    return OwnedBrand(
        id=str(brand_id),
        owner_user_id="user-1",
        name="Test Brand",
        logo_path=None,
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
    )


async def _delete_generation_with_fake_client(monkeypatch, fake_client):
    monkeypatch.setattr(generations, "get_service_client", lambda: fake_client)
    monkeypatch.setattr(
        generations,
        "_get_brand_or_404",
        lambda brand_id, user_id: _test_brand(brand_id),
    )
    await generations.delete_generation(
        UUID("10000000-0000-0000-0000-000000000001"),
        UUID("00000000-0000-0000-0000-000000000001"),
        current_user=SimpleNamespace(id="user-1"),
    )


@pytest.mark.asyncio
async def test_delete_generation_removes_image_before_row(monkeypatch):
    fake_client = FakeSupabaseClient(_sample_row())
    await _delete_generation_with_fake_client(monkeypatch, fake_client)

    removed_before_the_row = fake_client.storage_remove_calls[: fake_client.removes_before_delete]
    assert removed_before_the_row == [[fake_client.generation_row["image_path"]]]
    assert fake_client.deleted_generation_filters == {
        "id": "00000000-0000-0000-0000-000000000001",
        "brand_id": "10000000-0000-0000-0000-000000000001",
    }


@pytest.mark.asyncio
async def test_delete_generation_failed_row_does_not_need_storage(monkeypatch):
    fake_client = FakeSupabaseClient(
        _sample_row(status="failed", image_path=None),
        storage_error=FakeStorageError("Storage unavailable", status=500),
    )
    await _delete_generation_with_fake_client(monkeypatch, fake_client)

    assert fake_client.deleted_generation_filters is not None


@pytest.mark.asyncio
async def test_delete_generation_already_missing_image_deletes_row(monkeypatch):
    fake_client = FakeSupabaseClient(
        _sample_row(),
        storage_error=FakeStorageError("Object not found", status=404, code="NotFound"),
    )
    await _delete_generation_with_fake_client(monkeypatch, fake_client)

    assert fake_client.deleted_generation_filters is not None


@pytest.mark.asyncio
async def test_delete_generation_storage_failure_keeps_row(monkeypatch):
    fake_client = FakeSupabaseClient(
        _sample_row(),
        storage_error=FakeStorageError("Storage unavailable", status=500),
    )

    with pytest.raises(HTTPException) as exc_info:
        await _delete_generation_with_fake_client(monkeypatch, fake_client)

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail["error"]["code"] == "STORAGE_DELETE_FAILED"
    assert fake_client.deleted_generation_filters is None


async def _get_detail_with_fake_client(monkeypatch, fake_client):
    monkeypatch.setattr(generations, "get_service_client", lambda: fake_client)
    monkeypatch.setattr(
        generations,
        "_get_brand_or_404",
        lambda brand_id, user_id: _test_brand(brand_id),
    )
    return await generations.get_generation_detail(
        UUID("10000000-0000-0000-0000-000000000001"),
        UUID("00000000-0000-0000-0000-000000000001"),
        current_user=SimpleNamespace(id="user-1"),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("running_status", ["pending", "processing"])
async def test_get_generation_detail_returns_running_generation(monkeypatch, running_status):
    fake_client = FakeSupabaseClient(_sample_row(
        status=running_status,
        image_path=None,
        provider_request_id=None,
        created_at=datetime.now(UTC).isoformat(),
        completed_at=None,
    ))

    detail = await _get_detail_with_fake_client(monkeypatch, fake_client)

    assert detail.status == running_status
    assert detail.image_url is None
    assert detail.download_filename is None


@pytest.mark.asyncio
async def test_get_generation_detail_succeeded_returns_payload(monkeypatch):
    fake_client = FakeSupabaseClient(_sample_row())

    detail = await _get_detail_with_fake_client(monkeypatch, fake_client)

    assert detail.status == "succeeded"
    assert detail.id == "00000000-0000-0000-0000-000000000001"
    assert detail.image_url is not None


@pytest.mark.asyncio
async def test_generate_at_the_in_progress_limit_is_429_and_stores_nothing(monkeypatch):
    from app.models.generation import GenerateRequest

    db = FakeSupabase()
    brand = db.add_brand("user-1", "Test Brand")
    db.add_active_key(brand["id"], "openai")
    for _ in range(3):
        db.add_generation(
            brand["id"],
            status="processing",
            image_path=None,
            completed_at=None,
            created_at=datetime.now(UTC).isoformat(),
        )
    monkeypatch.setattr(generations, "get_service_client", lambda: db)
    monkeypatch.setattr(
        generations, "_get_brand_or_404", lambda brand_id, user: OwnedBrand.from_row(brand)
    )

    with pytest.raises(HTTPException) as exc_info:
        await generations.generate_image(
            UUID(brand["id"]),
            GenerateRequest(prompt="A cosy café", provider="openai", platform_preset="instagram_post"),
            current_user=SimpleNamespace(id="user-1"),
        )

    assert exc_info.value.status_code == 429
    error = exc_info.value.detail["error"]
    assert error["code"] == "GENERATION_LIMIT_REACHED"
    assert "Wait for one to finish" in error["message"]
    assert len(db.rows("generations")) == 3
