"""Brand and Brand Kit tools, called by an Agent over `/mcp`."""

import pytest

from app.core.auth import User
from app.services import brand_kits, brands
from tests.fakes import FakeSupabase
from tests.mcp_support import connect_agent

ALICE = User(id="user-alice", email="")
BOB = User(id="user-bob", email="")


@pytest.fixture
def db():
    return FakeSupabase()


@pytest.mark.asyncio
async def test_create_brand_adds_a_brand_the_user_owns(db):
    async with connect_agent(db, ALICE) as agent:
        created = await agent.call_tool("create_brand", {"name": "  Acme  "})
        listed = await agent.call_tool("list_brands", {})

    assert not created.isError
    assert created.structuredContent["name"] == "Acme"
    assert created.structuredContent["kit_status"] == "not_started"
    assert [b["id"] for b in listed.structuredContent["result"]] == [created.structuredContent["id"]]


@pytest.mark.asyncio
async def test_create_brand_with_too_short_a_name_is_a_tool_error_naming_the_rule(db):
    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("create_brand", {"name": " A "})

    assert result.isError
    assert (
        "VALIDATION_ERROR: name: Brand name must be between 2 and 120 characters"
        in result.content[0].text
    )
    assert db.rows("brands") == []


@pytest.mark.asyncio
async def test_rename_brand_renames_the_users_brand(db):
    brand = db.add_brand(ALICE.id, "Acme")

    async with connect_agent(db, ALICE) as agent:
        renamed = await agent.call_tool("rename_brand", {"brand_id": brand["id"], "name": "Acme Coffee"})
        read = await agent.call_tool("get_brand", {"brand_id": brand["id"]})

    assert not renamed.isError
    assert renamed.structuredContent["name"] == "Acme Coffee"
    assert read.structuredContent["name"] == "Acme Coffee"


@pytest.mark.asyncio
async def test_rename_brand_to_a_name_another_of_the_users_brands_has_is_a_tool_error(db):
    brand = db.add_brand(ALICE.id, "Acme")
    db.add_brand(ALICE.id, "Globex")

    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("rename_brand", {"brand_id": brand["id"], "name": "GLOBEX"})

    assert result.isError
    assert "DUPLICATE_BRAND_NAME: You already have a Brand with this name" in result.content[0].text


@pytest.mark.asyncio
async def test_rename_brand_with_too_long_a_name_is_a_tool_error_naming_the_rule(db):
    brand = db.add_brand(ALICE.id, "Acme")

    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("rename_brand", {"brand_id": brand["id"], "name": "x" * 121})

    assert result.isError
    assert (
        "VALIDATION_ERROR: name: Brand name must be between 2 and 120 characters"
        in result.content[0].text
    )


@pytest.mark.asyncio
async def test_rename_brand_of_another_user_reads_as_not_found(db):
    bobs = db.add_brand(BOB.id, "Bob Co")

    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("rename_brand", {"brand_id": bobs["id"], "name": "Mine Now"})

    assert result.isError
    assert "BRAND_NOT_FOUND: Brand not found" in result.content[0].text
    assert db.rows("brands")[0]["name"] == "Bob Co"


@pytest.mark.asyncio
async def test_get_brand_kit_returns_the_answers_summary_and_status(db):
    brand = db.add_brand(ALICE.id, "Acme")
    brand_kits.update_brand_kit(db, brands.get_owned_brand(db, ALICE, brand["id"]), {"tagline": "Coffee, fast", "tone": "playful"})

    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("get_brand_kit", {"brand_id": brand["id"]})

    assert not result.isError
    kit = result.structuredContent
    assert kit["brand_name"] == "Acme"
    assert kit["answers"]["tagline"] == "Coffee, fast"
    assert kit["answers"]["tone"] == "playful"
    assert kit["status"] == "in_progress"
    assert "Coffee, fast" in kit["summary"]


@pytest.mark.asyncio
async def test_get_brand_kit_of_a_brand_without_answers_is_not_started(db):
    brand = db.add_brand(ALICE.id, "Acme")

    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("get_brand_kit", {"brand_id": brand["id"]})

    assert not result.isError
    assert result.structuredContent["status"] == "not_started"
    assert result.structuredContent["summary"] is None


@pytest.mark.asyncio
async def test_get_brand_kit_with_a_malformed_brand_id_is_a_tool_error_naming_the_field(db):
    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("get_brand_kit", {"brand_id": "acme"})

    assert result.isError
    assert "brand_id" in result.content[0].text
    assert "UUID" in result.content[0].text


@pytest.mark.asyncio
async def test_get_brand_kit_of_another_users_brand_reads_as_not_found(db):
    bobs = db.add_brand(BOB.id, "Bob Co")

    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("get_brand_kit", {"brand_id": bobs["id"]})

    assert result.isError
    assert "BRAND_NOT_FOUND: Brand not found" in result.content[0].text


@pytest.mark.asyncio
async def test_update_brand_kit_replaces_the_answers_and_refreshes_status_and_summary(db):
    brand = db.add_brand(ALICE.id, "Acme")
    brand_kits.update_brand_kit(db, brands.get_owned_brand(db, ALICE, brand["id"]), {"tagline": "Old line", "avoid_words": "cheap"})

    async with connect_agent(db, ALICE) as agent:
        updated = await agent.call_tool(
            "update_brand_kit",
            {
                "brand_id": brand["id"],
                "tone": "friendly",
                "audience": "Busy commuters",
                "colors": ["#ff6600"],
            },
        )
        read = await agent.call_tool("get_brand_kit", {"brand_id": brand["id"]})

    assert not updated.isError
    kit = read.structuredContent
    assert kit["status"] == "complete"
    assert kit["answers"] == {
        "tagline": None,
        "tone": "friendly",
        "audience": "Busy commuters",
        "colors": ["#FF6600"],
        "avoid_words": None,
    }
    assert "Tone: friendly" in kit["summary"]
    assert "Colors: #FF6600" in kit["summary"]
    assert "Old line" not in kit["summary"]
    assert updated.structuredContent == kit


@pytest.mark.parametrize(
    ("answers", "error"),
    [
        ({"colors": ["#ff6600", "orange"]}, "VALIDATION_ERROR: colors: Invalid hex color: orange"),
        (
            {"tone": "grumpy"},
            (
                "VALIDATION_ERROR: tone: Input should be 'formal', 'casual', 'playful', "
                "'professional' or 'friendly'"
            ),
        ),
        ({"tagline": "x" * 161}, "VALIDATION_ERROR: tagline: Tagline must be 160 characters or less"),
    ],
)
@pytest.mark.asyncio
async def test_update_brand_kit_with_an_invalid_answer_is_a_tool_error_naming_the_field_and_rule(
    db, answers, error
):
    brand = db.add_brand(ALICE.id, "Acme")
    brand_kits.update_brand_kit(db, brands.get_owned_brand(db, ALICE, brand["id"]), {"tagline": "Coffee, fast"})

    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("update_brand_kit", {"brand_id": brand["id"], **answers})
        read = await agent.call_tool("get_brand_kit", {"brand_id": brand["id"]})

    assert result.isError
    assert error in result.content[0].text
    assert read.structuredContent["answers"]["tagline"] == "Coffee, fast"


@pytest.mark.asyncio
async def test_update_brand_kit_of_another_users_brand_reads_as_not_found(db):
    bobs = db.add_brand(BOB.id, "Bob Co")

    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("update_brand_kit", {"brand_id": bobs["id"], "tone": "casual"})

    assert result.isError
    assert "BRAND_NOT_FOUND: Brand not found" in result.content[0].text
    assert db.rows("brand_kits") == []
