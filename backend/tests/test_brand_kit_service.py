import pytest

from app.core.auth import User
from app.services import brand_kits, brands
from app.services.errors import InvalidInputError
from tests.fakes import FakeSupabase

ALICE = User(id="user-alice", email="alice@example.com")

COMPLETE_ANSWERS = {
    "tagline": "Coffee for night owls",
    "tone": "friendly",
    "audience": "Small cafés",
    "colors": ["#aa3300"],
    "avoid_words": "cheap",
}


@pytest.fixture
def db():
    return FakeSupabase()


@pytest.fixture
def brand(db):
    row = db.add_brand(ALICE.id, "Acme")
    return brands.get_owned_brand(db, ALICE, row["id"])


def test_brand_kit_of_new_brand_is_not_started_and_empty(db, brand):
    kit = brand_kits.get_brand_kit(db, brand)

    assert kit.status == "not_started"
    assert kit.summary is None
    assert kit.answers.colors == []


def test_update_with_all_required_answers_completes_kit_and_writes_summary(db, brand):
    kit = brand_kits.update_brand_kit(db, brand, COMPLETE_ANSWERS)

    assert kit.status == "complete"
    assert kit.completed_at is not None
    assert kit.answers.colors == ["#AA3300"]
    assert kit.summary == (
        "Brand: Acme\n"
        "Tagline: Coffee for night owls\n"
        "Tone: friendly\n"
        "Audience: Small cafés\n"
        "Colors: #AA3300\n"
        "Avoid: cheap"
    )
    assert brand_kits.get_brand_kit(db, brand) == kit
    assert brands.get_brand(db, ALICE, brand["id"]).kit_status == "complete"


def test_partial_answers_leave_kit_in_progress(db, brand):
    kit = brand_kits.update_brand_kit(db, brand, {"tagline": "Coffee for night owls"})

    assert kit.status == "in_progress"
    assert kit.completed_at is None
    assert "Tone: None specified" in kit.summary


def test_update_replaces_answers_and_refreshes_summary(db, brand):
    brand_kits.update_brand_kit(db, brand, COMPLETE_ANSWERS)

    kit = brand_kits.update_brand_kit(db, brand, {**COMPLETE_ANSWERS, "audience": "Students"})

    assert kit.answers.audience == "Students"
    assert "Audience: Students" in kit.summary


def test_completed_at_is_kept_while_kit_stays_complete(db, brand):
    first = brand_kits.update_brand_kit(db, brand, COMPLETE_ANSWERS)

    second = brand_kits.update_brand_kit(db, brand, {**COMPLETE_ANSWERS, "tagline": "New"})

    assert second.completed_at == first.completed_at


def test_clearing_a_required_answer_drops_kit_back_to_in_progress(db, brand):
    brand_kits.update_brand_kit(db, brand, COMPLETE_ANSWERS)

    kit = brand_kits.update_brand_kit(db, brand, {**COMPLETE_ANSWERS, "colors": []})

    assert kit.status == "in_progress"
    assert kit.completed_at is None


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        ({"colors": ["red"]}, "colors: Invalid hex color: red"),
        ({"colors": ["#000000", "#111111", "#222222", "#333333"]}, "colors: At most 3 colors are allowed"),
        ({"tagline": "x" * 161}, "tagline: Tagline must be 160 characters or less"),
        ({"audience": "x"}, "audience: Audience must be at least 2 characters"),
        ({"avoid_words": "x" * 501}, "avoid_words: Avoid words must be 500 characters or less"),
    ],
)
def test_invalid_answers_are_rejected_with_actionable_message(db, brand, answers, message):
    with pytest.raises(InvalidInputError) as exc_info:
        brand_kits.update_brand_kit(db, brand, answers)

    assert exc_info.value.message == message
    assert brand_kits.get_brand_kit(db, brand).status == "not_started"


def test_tone_outside_allowed_values_is_rejected(db, brand):
    with pytest.raises(InvalidInputError) as exc_info:
        brand_kits.update_brand_kit(db, brand, {"tone": "grumpy"})

    assert "tone" in exc_info.value.message
