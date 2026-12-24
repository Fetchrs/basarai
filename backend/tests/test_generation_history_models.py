import pytest

from app.models.generation import (
    GenerationDetailResponse,
    GenerationHistoryItem,
    GenerationHistoryPage,
)


def _make_item(**overrides):
    base = {
        "id": "00000000-0000-0000-0000-000000000001",
        "kind": "image",
        "prompt_excerpt": "A modern minimal office…",
        "provider": "openai",
        "model": "gpt-image-2",
        "platform_preset": "instagram_post",
        "width": 1080,
        "height": 1080,
        "logo_mode": "none",
        "status": "succeeded",
        "image_url": "https://example.com/image.png",
        "video_url": None,
        "poster_url": None,
        "start_image_generation_id": None,
        "length_seconds": None,
        "cost_estimate_usd": None,
        "warnings": [],
        "download_filename": None,
        "error_message": None,
        "created_at": "2026-06-07T12:30:00Z",
        "completed_at": "2026-06-07T12:30:15Z",
    }
    base.update(overrides)
    return GenerationHistoryItem(**base)


@pytest.mark.parametrize("running_status", ["pending", "processing"])
def test_history_item_accepts_running_status(running_status):
    item = _make_item(status=running_status, image_url=None, completed_at=None)
    assert item.status == running_status


def test_history_item_rejects_unknown_status():
    with pytest.raises(ValueError):
        _make_item(status="exploded")


def test_history_item_failed_exposes_error_message():
    item = _make_item(
        status="failed",
        image_url=None,
        error_message="Rate limit exceeded",
    )
    assert item.image_url is None
    assert item.error_message == "Rate limit exceeded"


@pytest.mark.parametrize("bad_size", [0, 1, 23, 25, -1])
def test_history_page_rejects_any_size_other_than_24(bad_size):
    with pytest.raises(ValueError, match="page_size"):
        GenerationHistoryPage(
            items=[], counts={"image": 0, "video": 0}, next_cursor=None, page_size=bad_size
        )


def test_history_detail_rejects_unknown_status():
    with pytest.raises(ValueError, match="status"):
        GenerationDetailResponse(
            id="abc",
            kind="image",
            prompt="text",
            provider="openai",
            model="gpt-image-2",
            platform_preset="instagram_post",
            width=1080,
            height=1080,
            logo_mode="none",
            status="exploded",
            provider_request_id=None,
            image_url=None,
            video_url=None,
            poster_url=None,
            start_image_generation_id=None,
            length_seconds=None,
            cost_estimate_usd=None,
            warnings=[],
            download_filename=None,
            error_code=None,
            error_message=None,
            created_at="2026-06-07T12:30:00Z",
            completed_at=None,
        )
