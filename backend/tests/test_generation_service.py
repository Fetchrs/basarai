import io
from uuid import uuid4

import pytest
from PIL import Image

from app.core.auth import User
from app.models.generation import GenerateRequest
from app.services import brands, generations
from app.services.errors import (
    BrandNotFoundError,
    GenerationNotFoundError,
    InvalidInputError,
    LogoRequiredError,
    MissingProviderKeyError,
    ProviderFailedError,
    StorageFailedError,
)
from app.services.providers.base import ProviderError, ProviderResult
from tests.fakes import FakeStorageError, FakeSupabase

ALICE = User(id="user-alice", email="alice@example.com")
BOB = User(id="user-bob", email="bob@example.com")


def _png(width: int = 64, height: int = 64) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), "red").save(out, format="PNG")
    return out.getvalue()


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


def test_generation_of_another_brand_reads_as_not_found(db, brand):
    other_brand = db.add_brand(BOB.id, "Bob Co")
    foreign = db.add_generation(other_brand["id"])

    with pytest.raises(GenerationNotFoundError):
        generations.get_generation(db, brand, foreign["id"])
    with pytest.raises(GenerationNotFoundError):
        generations.delete_generation(db, brand, foreign["id"])
    with pytest.raises(GenerationNotFoundError):
        generations.get_generation(db, brand, str(uuid4()))

    assert foreign["image_path"] in db.objects


# Reading history


def test_get_generation_returns_finished_generation(db, brand):
    gen = db.add_generation(brand["id"])

    assert generations.get_generation(db, brand, gen["id"])["id"] == gen["id"]


def test_list_generations_is_newest_first_and_filterable(db, brand):
    old = db.add_generation(brand["id"], created_at="2026-01-01T00:00:00+00:00")
    failed = db.add_generation(
        brand["id"], status="failed", image_path=None, created_at="2026-02-01T00:00:00+00:00"
    )
    gemini = db.add_generation(
        brand["id"], provider="gemini", created_at="2026-03-01T00:00:00+00:00"
    )

    everything = generations.list_generations(db, brand)
    only_failed = generations.list_generations(db, brand, status="failed")
    only_gemini = generations.list_generations(db, brand, provider="gemini")

    assert [r["id"] for r in everything.rows] == [gemini["id"], failed["id"], old["id"]]
    assert everything.next_cursor is None
    assert [r["id"] for r in only_failed.rows] == [failed["id"]]
    assert [r["id"] for r in only_gemini.rows] == [gemini["id"]]


def test_list_generations_pages_after_a_full_page(db, brand):
    for day in range(1, generations.HISTORY_PAGE_SIZE + 2):
        db.add_generation(brand["id"], created_at=f"2026-01-{day:02d}T00:00:00+00:00")

    page = generations.list_generations(db, brand)

    assert len(page.rows) == generations.HISTORY_PAGE_SIZE
    assert page.next_cursor is not None


@pytest.mark.parametrize(
    "filters",
    [{"provider": "midjourney"}, {"status": "exploded"}, {"cursor": "not-a-cursor!!"}],
)
def test_list_generations_rejects_invalid_filters(db, brand, filters):
    with pytest.raises(InvalidInputError):
        generations.list_generations(db, brand, **filters)


# Deleting


def test_delete_generation_removes_row_and_stored_image(db, brand):
    gen = db.add_generation(brand["id"])

    generations.delete_generation(db, brand, gen["id"])

    assert gen["image_path"] not in db.objects
    with pytest.raises(GenerationNotFoundError):
        generations.get_generation(db, brand, gen["id"])


def test_delete_generation_tolerates_already_missing_image(db, brand):
    gen = db.add_generation(brand["id"])
    db.storage_error = FakeStorageError("Object not found", status=404, code="NotFound")

    generations.delete_generation(db, brand, gen["id"])

    with pytest.raises(GenerationNotFoundError):
        generations.get_generation(db, brand, gen["id"])


def test_delete_generation_keeps_row_when_storage_fails(db, brand):
    gen = db.add_generation(brand["id"])
    db.storage_error = FakeStorageError("Storage unavailable", status=500)

    with pytest.raises(StorageFailedError) as exc_info:
        generations.delete_generation(db, brand, gen["id"])

    assert exc_info.value.code == "STORAGE_DELETE_FAILED"
    assert generations.get_generation(db, brand, gen["id"])["id"] == gen["id"]


# Starting a Generation


def _provider_returning(image: bytes):
    async def call(provider, **_kwargs):
        return ProviderResult(image_bytes=image, request_id="req_123")

    return call


def _provider_raising(error: Exception):
    async def call(provider, **_kwargs):
        raise error

    return call


@pytest.mark.asyncio
async def test_start_generation_stores_image_and_succeeds(db, brand):
    db.add_active_key(brand["id"], "openai")

    row = await generations.start_generation(
        db, brand, _request(), call_provider=_provider_returning(_png())
    )

    assert row["status"] == "succeeded"
    assert row["provider_request_id"] == "req_123"
    stored = Image.open(io.BytesIO(db.objects[row["image_path"]]))
    assert stored.size == (1080, 1080)


@pytest.mark.asyncio
async def test_start_generation_accepts_raw_input(db, brand):
    db.add_active_key(brand["id"], "openai")

    row = await generations.start_generation(
        db,
        brand,
        {"prompt": "A cosy café", "provider": "openai", "platform_preset": "instagram_post"},
        call_provider=_provider_returning(_png()),
    )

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
    db.add_active_key(brand["id"], "openai")

    with pytest.raises(LogoRequiredError):
        await generations.start_generation(db, brand, _request(logo_mode=logo_mode))
    assert db.rows("generations") == []


@pytest.mark.asyncio
async def test_missing_provider_key_is_reported_before_anything_is_stored(db, brand):
    db.add_active_key(brand["id"], "openai")

    with pytest.raises(MissingProviderKeyError) as exc_info:
        await generations.start_generation(db, brand, _request(provider="gemini"))

    assert "gemini" in exc_info.value.message
    assert db.rows("generations") == []


@pytest.mark.asyncio
async def test_provider_failure_marks_generation_failed(db, brand):
    db.add_active_key(brand["id"], "openai")
    refused = ProviderError("CONTENT_POLICY", "The provider refused this prompt.")

    with pytest.raises(ProviderFailedError) as exc_info:
        await generations.start_generation(
            db, brand, _request(), call_provider=_provider_raising(refused)
        )

    assert (exc_info.value.code, exc_info.value.message) == (
        "CONTENT_POLICY",
        "The provider refused this prompt.",
    )
    [row] = db.rows("generations")
    assert (row["status"], row["error_code"]) == ("failed", "CONTENT_POLICY")
