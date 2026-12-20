from uuid import uuid4

import pytest

from app.core.auth import User
from app.services import brands
from app.services.errors import BrandNotFoundError, ConflictError, InvalidInputError
from tests.fakes import FakeSupabase

ALICE = User(id="user-alice", email="alice@example.com")
BOB = User(id="user-bob", email="bob@example.com")


@pytest.fixture
def db():
    return FakeSupabase()


def test_get_brand_returns_own_brand(db):
    brand = db.add_brand(ALICE.id, "Acme")

    result = brands.get_brand(db, ALICE, brand["id"])

    assert result.id == brand["id"]
    assert result.name == "Acme"
    assert result.kit_status == "not_started"


def test_another_users_brand_reads_as_not_found(db):
    brand = db.add_brand(BOB.id, "Bob Co")

    with pytest.raises(BrandNotFoundError) as other:
        brands.get_brand(db, ALICE, brand["id"])
    with pytest.raises(BrandNotFoundError) as missing:
        brands.get_brand(db, ALICE, str(uuid4()))

    assert (other.value.code, other.value.message) == (missing.value.code, missing.value.message)


def test_create_brand_trims_name_and_is_listed(db):
    created = brands.create_brand(db, ALICE, "  Acme Coffee  ")

    assert created.name == "Acme Coffee"
    assert [b.name for b in brands.list_brands(db, ALICE)] == ["Acme Coffee"]


@pytest.mark.parametrize("bad_name", ["A", "   x   ", "x" * 121])
def test_create_brand_rejects_name_outside_length_rule(db, bad_name):
    with pytest.raises(InvalidInputError) as exc_info:
        brands.create_brand(db, ALICE, bad_name)

    assert exc_info.value.code == "VALIDATION_ERROR"
    assert exc_info.value.message == "name: Brand name must be between 2 and 120 characters"
    assert brands.list_brands(db, ALICE) == []


def test_create_brand_rejects_case_insensitive_duplicate_for_same_user(db):
    brands.create_brand(db, ALICE, "Acme")

    with pytest.raises(ConflictError) as exc_info:
        brands.create_brand(db, ALICE, "ACME")

    assert exc_info.value.code == "DUPLICATE_BRAND_NAME"
    assert exc_info.value.message == "You already have a Brand with this name"


def test_same_name_is_allowed_for_different_users(db):
    brands.create_brand(db, BOB, "Acme")

    assert brands.create_brand(db, ALICE, "Acme").name == "Acme"


def test_list_brands_only_shows_own_brands_with_kit_status(db):
    mine = db.add_brand(ALICE.id, "Mine")
    db.add_brand(BOB.id, "Theirs")
    db.rows("brand_kits").append({"brand_id": mine["id"], "status": "complete"})

    listed = brands.list_brands(db, ALICE)

    assert [(b.name, b.kit_status) for b in listed] == [("Mine", "complete")]


def test_rename_brand_changes_name(db):
    brand = db.add_brand(ALICE.id, "Acme")

    renamed = brands.rename_brand(db, ALICE, brand["id"], " Acme Roasters ")

    assert renamed.name == "Acme Roasters"
    assert brands.get_brand(db, ALICE, brand["id"]).name == "Acme Roasters"


def test_rename_brand_to_existing_name_is_conflict(db):
    db.add_brand(ALICE.id, "Acme")
    other = db.add_brand(ALICE.id, "Beta")

    with pytest.raises(ConflictError):
        brands.rename_brand(db, ALICE, other["id"], "acme")


def test_rename_brand_applies_name_rule(db):
    brand = db.add_brand(ALICE.id, "Acme")

    with pytest.raises(InvalidInputError):
        brands.rename_brand(db, ALICE, brand["id"], "x")


def test_rename_another_users_brand_is_not_found(db):
    brand = db.add_brand(BOB.id, "Bob Co")

    with pytest.raises(BrandNotFoundError):
        brands.rename_brand(db, ALICE, brand["id"], "Mine Now")
    assert brands.get_brand(db, BOB, brand["id"]).name == "Bob Co"
