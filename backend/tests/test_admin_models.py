from datetime import UTC, datetime

import pytest
from fastapi import HTTPException

from app.models.admin import AdminBrandListItem, AdminBrandsPage
from app.routers.admin import _brands_range, _to_stats_response


def _make_admin_stats_row(**overrides):
    base = {
        "total_accounts": 12,
        "total_brands": 19,
        "total_generations": 40,
        "generations_pending": 3,
        "generations_processing": 2,
        "generations_succeeded": 29,
        "generations_failed": 6,
        "generations_openai": 18,
        "generations_openrouter": 5,
        "generations_gemini": 17,
        "generations_last_7d": 11,
        "generations_last_30d": 34,
        "brand_kits_complete": 15,
        "active_provider_keys": 8,
        "generations_image": 28,
        "generations_video": 12,
        "videos_succeeded_by_length_last_30d": [
            {"length_seconds": 4, "count": 3},
            {"length_seconds": 12, "count": 2},
        ],
        "failures_last_30d": [
            {"error_code": "RATE_LIMITED", "images": 3, "videos": 1},
            {"error_code": "MODEL_RETIRED", "images": 0, "videos": 2},
        ],
        "video_seconds_median_last_30d": 48.5,
        "video_seconds_p90_last_30d": 131.2,
        "gemini_keys_without_video_access": 2,
    }
    base.update(overrides)
    return base


def test_admin_stats_response_maps_flat_view_row_to_nested_breakdowns():
    stats = _to_stats_response(_make_admin_stats_row())

    assert stats.total_accounts == 12
    assert stats.total_brands == 19
    assert stats.total_generations == 40
    assert stats.generations_by_status.pending == 3
    assert stats.generations_by_status.processing == 2
    assert stats.generations_by_status.succeeded == 29
    assert stats.generations_by_status.failed == 6
    assert stats.generations_by_provider.openai == 18
    assert stats.generations_by_provider.openrouter == 5
    assert stats.generations_by_provider.gemini == 17
    assert stats.generations_last_7d == 11
    assert stats.generations_last_30d == 34
    assert stats.brand_kits_complete == 15
    assert stats.active_provider_keys == 8
    assert (
        stats.generations_by_status.pending
        + stats.generations_by_status.processing
        + stats.generations_by_status.succeeded
        + stats.generations_by_status.failed
        == stats.total_generations
    )
    assert (
        stats.generations_by_provider.openai
        + stats.generations_by_provider.gemini
        + stats.generations_by_provider.openrouter
        == stats.total_generations
    )


def test_admin_stats_response_counts_images_and_videos_apart():
    stats = _to_stats_response(_make_admin_stats_row())

    assert stats.generations_by_kind.image == 28
    assert stats.generations_by_kind.video == 12
    assert stats.gemini_keys_without_video_access == 2


def test_video_spend_adds_up_the_cost_estimates_users_saw():
    stats = _to_stats_response(_make_admin_stats_row())

    # Three 4 s videos at $0.28 and two 12 s videos at $0.83.
    assert stats.video_spend_last_30d_usd == 2.50


def test_admin_stats_response_lists_failures_by_code_and_kind():
    stats = _to_stats_response(_make_admin_stats_row())

    assert [failure.model_dump() for failure in stats.failures_last_30d] == [
        {"error_code": "RATE_LIMITED", "images": 3, "videos": 1},
        {"error_code": "MODEL_RETIRED", "images": 0, "videos": 2},
    ]


def test_admin_stats_response_says_how_long_videos_take():
    stats = _to_stats_response(_make_admin_stats_row())

    assert stats.video_seconds_last_30d is not None
    assert stats.video_seconds_last_30d.median == 48.5
    assert stats.video_seconds_last_30d.p90 == 131.2


def test_admin_stats_response_without_videos_has_no_times_spend_or_failures():
    stats = _to_stats_response(
        _make_admin_stats_row(
            generations_video=0,
            videos_succeeded_by_length_last_30d=[],
            failures_last_30d=[],
            video_seconds_median_last_30d=None,
            video_seconds_p90_last_30d=None,
        )
    )

    assert stats.video_seconds_last_30d is None
    assert stats.video_spend_last_30d_usd == 0
    assert stats.failures_last_30d == []


def _make_admin_brand_item(**overrides):
    base = {
        "id": "00000000-0000-0000-0000-000000000001",
        "name": "Acme",
        "owner_user_id": "00000000-0000-0000-0000-000000000010",
        "owner_full_name": "Ada Lovelace",
        "kit_status": "complete",
        "generation_count": 4,
        "video_count": 1,
        "has_active_key": True,
        "created_at": datetime(2026, 6, 19, 12, 30, tzinfo=UTC),
    }
    base.update(overrides)
    return AdminBrandListItem(**base)


def test_admin_brand_item_counts_its_videos():
    assert _make_admin_brand_item(generation_count=4, video_count=1).video_count == 1


def test_admin_brands_page_shape():
    first = _make_admin_brand_item()
    second = _make_admin_brand_item(
        id="00000000-0000-0000-0000-000000000002",
        owner_full_name=None,
        generation_count=0,
        has_active_key=False,
    )

    page = AdminBrandsPage(items=[first, second], page=2, per_page=24, total=50)

    assert page.items == [first, second]
    assert page.page == 2
    assert page.per_page == 24
    assert page.total == 50


@pytest.mark.parametrize(
    ("page", "per_page", "expected"),
    [
        (1, 24, (0, 23)),
        (2, 24, (24, 47)),
        (3, 10, (20, 29)),
    ],
)
def test_brands_range_returns_inclusive_postgrest_range(page, per_page, expected):
    assert _brands_range(page, per_page) == expected


@pytest.mark.parametrize(
    ("page", "per_page"),
    [
        (0, 24),
        (1, 0),
        (1, 101),
    ],
)
def test_brands_range_rejects_out_of_bounds_values(page, per_page):
    with pytest.raises(HTTPException) as exc:
        _brands_range(page, per_page)

    assert exc.value.detail["error"]["code"] == "VALIDATION_ERROR"
