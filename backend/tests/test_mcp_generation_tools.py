"""Generation tools, called by an Agent over `/mcp`."""

import base64
import io
import threading

import anyio
import pytest
from PIL import Image

from app.core.auth import User
from app.mcp_server.generation_tools import GenerationRuntime
from app.services import brands, generations, presets
from app.services.providers.base import ProviderError
from app.services.providers.gemini_omni import Interaction
from tests.fakes import (
    FakeBackground,
    FakeOmni,
    FakeSupabase,
    ago,
    mp4,
    png,
    provider_returning,
)
from tests.mcp_support import connect_agent
from tests.test_platform_preset_schema import database_platform_presets

ALICE = User(id="user-alice", email="")
BOB = User(id="user-bob", email="")


@pytest.fixture
def db():
    return FakeSupabase()


@pytest.fixture
def background():
    runner = FakeBackground()
    yield runner
    for unrun in runner.queued:
        unrun.close()


@pytest.fixture
def omni():
    return FakeOmni([Interaction("completed")], clip=mp4(720, 1280))


@pytest.fixture
def runtime(background, omni):
    """Background work waits for the test; get_generation waits briefly."""
    return GenerationRuntime(
        call_provider=provider_returning(png(1080, 1920)),
        omni=omni,
        run_in_background=background,
        wait_seconds=0.2,
        poll_interval_seconds=0.01,
    )


@pytest.fixture
def brand(db):
    row = db.add_brand(ALICE.id, "Acme")
    db.add_active_key(row["id"], "openai")
    return row


def _generate_args(brand, **overrides) -> dict:
    return {
        "brand_id": brand["id"],
        "prompt": "A cosy café at dawn",
        "provider": "openai",
        "platform_preset": "instagram_story",
        **overrides,
    }


@pytest.fixture
def video_brand(db, brand):
    db.add_active_key(brand["id"], "gemini")
    return brand


def _video_args(brand, **overrides) -> dict:
    return {
        "brand_id": brand["id"],
        "prompt": "Steam rises from a cup",
        "platform_preset": "instagram_reel",
        **overrides,
    }


@pytest.mark.asyncio
async def test_generation_options_offer_only_platform_presets_the_database_accepts(db):
    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("list_generation_options", {})

    options = result.structuredContent
    assert not result.isError
    assert {p["id"] for p in options["providers"]} == {"openai", "gemini", "openrouter"}
    assert {m["id"] for m in options["logo_modes"]} == {"none", "prompt", "watermark", "both"}
    presets = {p["id"]: p for p in options["platform_presets"]}
    assert presets["instagram_story"]["width"] == 1080
    assert presets["instagram_story"]["height"] == 1920
    assert set(presets) <= database_platform_presets()


@pytest.mark.asyncio
async def test_generation_options_give_each_platform_preset_its_kind(db):
    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("list_generation_options", {})

    presets = {p["id"]: p for p in result.structuredContent["platform_presets"]}
    kinds = [p["kind"] for p in presets.values()]
    assert (kinds.count("image"), kinds.count("video")) == (13, 9)
    assert presets["instagram_story"]["kind"] == "image"
    assert presets["instagram_reel"] == {
        "id": "instagram_reel",
        "label": "Instagram Reel",
        "kind": "video",
        "width": 720,
        "height": 1280,
    }


@pytest.mark.asyncio
async def test_generation_options_price_each_video_length(db):
    async with connect_agent(db, ALICE) as agent:
        result = await agent.call_tool("list_generation_options", {})

    assert result.structuredContent["video_lengths"] == [
        {"seconds": 4, "cost_estimate_usd": 0.28},
        {"seconds": 8, "cost_estimate_usd": 0.56},
        {"seconds": 12, "cost_estimate_usd": 0.83},
    ]


@pytest.mark.asyncio
async def test_generate_image_refuses_a_video_preset(db, brand, runtime):
    async with connect_agent(db, ALICE, runtime) as agent:
        tools = {tool.name: tool for tool in (await agent.list_tools()).tools}
        result = await agent.call_tool(
            "generate_image", _generate_args(brand, platform_preset="instagram_reel")
        )

    assert result.isError
    assert db.rows("generations") == []
    assert "instagram_reel_cover" in str(tools["generate_image"].inputSchema)
    assert "'instagram_reel'" not in str(tools["generate_image"].inputSchema)


@pytest.mark.asyncio
async def test_every_tool_result_says_an_image_generation_is_an_image(
    db, brand, runtime, background
):
    async with connect_agent(db, ALICE, runtime) as agent:
        started = await agent.call_tool("generate_image", _generate_args(brand))
        await background.run_all()
        read = await agent.call_tool(
            "get_generation", {"generation_id": started.structuredContent["id"]}
        )
        listed = await agent.call_tool("list_generations", {"brand_id": brand["id"]})

    [in_history] = listed.structuredContent["generations"]
    for generation in (started.structuredContent, read.structuredContent, in_history):
        assert generation["kind"] == "image"
        assert generation["video_url"] is None
        assert generation["cost_estimate_usd"] is None
        assert generation["length_seconds"] is None
        assert generation["start_image_generation_id"] is None
        assert generation["warnings"] == []


@pytest.mark.asyncio
async def test_tool_descriptions_state_the_limits_in_force(db, monkeypatch):
    monkeypatch.setattr(generations, "IN_PROGRESS_LIMIT", 5)
    monkeypatch.setattr(generations, "HISTORY_PAGE_SIZE", 30)

    async with connect_agent(db, ALICE, GenerationRuntime(wait_seconds=20)) as agent:
        tools = {tool.name: tool.description for tool in (await agent.list_tools()).tools}

    assert "At most 5 of your Generations" in tools["generate_image"]
    assert "At most 5 of your Generations" in tools["generate_video"]
    assert "waits up to about 20 seconds" in tools["get_generation"]
    assert "30 per page" in tools["list_generations"]


@pytest.mark.asyncio
async def test_generate_video_describes_its_cost_estimates_and_whose_bill_it_is(db, monkeypatch):
    async with connect_agent(db, ALICE) as agent:
        tools = {tool.name: tool.description for tool in (await agent.list_tools()).tools}
    monkeypatch.setattr(presets, "VIDEO_PRICE_PER_SECOND_USD", 1.0)
    async with connect_agent(db, ALICE) as agent:
        repriced = {tool.name: tool.description for tool in (await agent.list_tools()).tools}

    description = tools["generate_video"]
    assert "$0.28 for 4 seconds, $0.56 for 8 seconds or $0.83 for 12 seconds" in description
    assert "Gemini bill" in description
    assert "only the videos the User asked for" in description
    assert "$4.00 for 4 seconds, $8.00 for 8 seconds or $12.00 for 12" in repriced["generate_video"]


@pytest.mark.asyncio
async def test_generate_image_returns_a_pending_generation_the_web_history_shows(
    db, brand, runtime
):
    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool("generate_image", _generate_args(brand))

    started = result.structuredContent
    assert not result.isError
    assert started["status"] == "pending"
    assert started["image_url"] is None
    owned = brands.get_owned_brand(db, ALICE, brand["id"])
    history = generations.list_generations(db, owned)
    assert [row["id"] for row in history.rows] == [started["id"]]
    assert history.rows[0]["status"] == "pending"


@pytest.mark.asyncio
async def test_an_agent_makes_an_image_with_openrouter(db, brand, runtime, background):
    db.add_active_key(brand["id"], "openrouter")

    async with connect_agent(db, ALICE, runtime) as agent:
        started = await agent.call_tool(
            "generate_image", _generate_args(brand, provider="openrouter")
        )
        await background.run_all()
        made = await agent.call_tool(
            "get_generation",
            {"brand_id": brand["id"], "generation_id": started.structuredContent["id"]},
        )
        history = await agent.call_tool(
            "list_generations", {"brand_id": brand["id"], "provider": "openrouter"}
        )

    assert not started.isError, started.content
    assert made.structuredContent["status"] == "succeeded"
    assert made.structuredContent["provider"] == "openrouter"
    assert [g["id"] for g in history.structuredContent["generations"]] == [
        started.structuredContent["id"]
    ]


@pytest.mark.asyncio
async def test_generate_image_never_blocks_the_event_loop_on_the_database(db, brand, runtime):
    db.calling_threads.clear()

    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool("generate_image", _generate_args(brand))

    assert not result.isError
    assert db.calling_threads
    assert threading.get_ident() not in db.calling_threads


@pytest.mark.asyncio
async def test_succeeded_generation_returns_its_url_and_a_small_preview(
    db, brand, runtime, background
):
    async with connect_agent(db, ALICE, runtime) as agent:
        started = await agent.call_tool("generate_image", _generate_args(brand))
        await background.run_all()
        result = await agent.call_tool(
            "get_generation", {"generation_id": started.structuredContent["id"]}
        )

    generation = result.structuredContent
    assert not result.isError
    assert generation["status"] == "succeeded"
    assert generation["prompt"] == "A cosy café at dawn"
    assert generation["provider"] == "openai"
    assert generation["platform_preset"] == "instagram_story"
    assert generation["logo_mode"] == "none"
    assert generation["image_url"].endswith(f"/generations/{generation['id']}.png")
    images = [block for block in result.content if block.type == "image"]
    assert len(images) == 1
    assert images[0].mimeType == "image/png"
    preview = Image.open(io.BytesIO(base64.b64decode(images[0].data)))
    assert preview.size == (288, 512)


@pytest.mark.asyncio
async def test_succeeded_generation_whose_image_cannot_be_read_still_returns_its_url(
    db, brand, runtime, caplog
):
    done = db.add_generation(brand["id"])
    del db.objects[done["image_path"]]

    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool("get_generation", {"generation_id": done["id"]})

    assert not result.isError
    assert result.structuredContent["image_url"].endswith(f"/generations/{done['id']}.png")
    assert [block.type for block in result.content] == ["text"]
    assert "preview unavailable" in caplog.text
    assert not [r for r in caplog.records if r.exc_info]


# Making videos


@pytest.mark.asyncio
async def test_generate_video_returns_a_pending_generation_the_web_history_shows(
    db, video_brand, runtime
):
    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool("generate_video", _video_args(video_brand))

    started = result.structuredContent
    assert not result.isError
    assert (started["kind"], started["status"], started["provider"]) == (
        "video", "pending", "gemini",
    )
    assert (started["length_seconds"], started["cost_estimate_usd"]) == (8, 0.56)
    assert started["logo_mode"] == "none"
    assert started["start_image_generation_id"] is None
    assert started["warnings"] == []
    owned = brands.get_owned_brand(db, ALICE, video_brand["id"])
    [row] = generations.list_generations(db, owned).rows
    assert (row["id"], row["kind"], row["status"]) == (started["id"], "video", "pending")


@pytest.mark.asyncio
async def test_generate_video_warns_that_a_start_image_of_another_shape_will_be_cropped(
    db, video_brand, runtime
):
    square = db.add_generation(video_brand["id"], width=1080, height=1080)

    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool(
            "generate_video",
            _video_args(video_brand, length_seconds=12, start_image_generation_id=square["id"]),
        )

    started = result.structuredContent
    assert (started["length_seconds"], started["cost_estimate_usd"]) == (12, 0.83)
    assert started["start_image_generation_id"] == square["id"]
    assert started["warnings"] == [
        "The Start Image is 1:1, so Google will center-crop it to 9:16."
    ]


@pytest.mark.asyncio
async def test_generate_video_never_blocks_the_event_loop_on_the_database(
    db, video_brand, runtime
):
    db.calling_threads.clear()

    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool("generate_video", _video_args(video_brand))

    assert not result.isError
    assert db.calling_threads
    assert threading.get_ident() not in db.calling_threads


@pytest.mark.asyncio
async def test_a_succeeded_video_returns_its_mp4_link_and_its_first_frame_as_the_preview(
    db, video_brand, runtime, background
):
    async with connect_agent(db, ALICE, runtime) as agent:
        started = await agent.call_tool("generate_video", _video_args(video_brand))
        await background.run_all()
        result = await agent.call_tool(
            "get_generation", {"generation_id": started.structuredContent["id"]}
        )
        listed = await agent.call_tool("list_generations", {"brand_id": video_brand["id"]})

    video = result.structuredContent
    assert not result.isError
    assert (video["status"], video["length_seconds"]) == ("succeeded", 8)
    assert video["image_url"] is None
    assert f"/generations/{video['id']}." in video["video_url"]
    assert video["video_url"].endswith(".mp4")
    assert f"succeeded: {video['video_url']}" in result.content[0].text
    [preview] = [block for block in result.content if block.type == "image"]
    assert preview.mimeType == "image/png"
    frame = Image.open(io.BytesIO(base64.b64decode(preview.data)))
    assert frame.size == (288, 512)
    red, green, blue = frame.convert("RGB").getpixel((144, 256))
    assert red > 200 and green < 50 and blue < 50
    assert listed.structuredContent["generations"] == [video]


@pytest.mark.asyncio
async def test_a_running_video_says_how_long_videos_take(db, video_brand, runtime):
    async with connect_agent(db, ALICE, runtime) as agent:
        started = await agent.call_tool("generate_video", _video_args(video_brand))
        result = await agent.call_tool(
            "get_generation", {"generation_id": started.structuredContent["id"]}
        )

    assert not result.isError
    assert (
        "Videos usually take under a minute, sometimes a few. Call get_generation again."
        in result.content[0].text
    )


@pytest.mark.asyncio
async def test_a_failed_video_has_the_error_the_web_app_shows(
    db, video_brand, runtime, background, omni
):
    omni.create_error = ProviderError(
        "VIDEO_NOT_AVAILABLE", "This Gemini key can't make videos. Turn on billing."
    )

    async with connect_agent(db, ALICE, runtime) as agent:
        started = await agent.call_tool("generate_video", _video_args(video_brand))
        await background.run_all()
        result = await agent.call_tool(
            "get_generation", {"generation_id": started.structuredContent["id"]}
        )

    video = result.structuredContent
    owned = brands.get_owned_brand(db, ALICE, video_brand["id"])
    shown_on_the_web = generations.get_generation(db, owned, video["id"])
    assert not result.isError
    assert (video["status"], video["error_code"]) == ("failed", "VIDEO_NOT_AVAILABLE")
    assert video["error_message"] == shown_on_the_web["error_message"]
    assert "This Gemini key can't make videos. Turn on billing." in result.content[0].text
    assert video["video_url"] is None
    assert [block.type for block in result.content] == ["text"]


@pytest.mark.asyncio
async def test_generate_video_refuses_an_image_preset(db, video_brand, runtime):
    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool(
            "generate_video", _video_args(video_brand, platform_preset="instagram_story")
        )

    assert result.isError
    assert "instagram_story_video" in result.content[0].text
    assert db.rows("generations") == []


@pytest.mark.asyncio
async def test_generate_video_refuses_a_length_that_is_not_offered(db, video_brand, runtime):
    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool(
            "generate_video", _video_args(video_brand, length_seconds=5)
        )

    assert result.isError
    assert "4, 8 or 12" in result.content[0].text
    assert db.rows("generations") == []


@pytest.mark.asyncio
@pytest.mark.parametrize("problem", ["a video", "still running", "another Brand's", "missing"])
async def test_generate_video_refuses_a_start_image_that_cannot_be_used(
    db, video_brand, runtime, problem
):
    if problem == "a video":
        start_image = db.add_generation(video_brand["id"], kind="video", image_path=None)
    elif problem == "still running":
        start_image = db.add_generation(
            video_brand["id"], status="processing", image_path=None, completed_at=None
        )
    elif problem == "another Brand's":
        start_image = db.add_generation(db.add_brand(BOB.id, "Bob's")["id"])
    else:
        start_image = {"id": "00000000-0000-0000-0000-000000000000"}
    before = len(db.rows("generations"))

    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool(
            "generate_video",
            _video_args(video_brand, start_image_generation_id=start_image["id"]),
        )

    assert result.isError
    assert "It must be one of this Brand's finished images." in result.content[0].text
    assert len(db.rows("generations")) == before


@pytest.mark.asyncio
async def test_a_video_without_a_gemini_key_is_a_tool_error_pointing_to_the_web_app(
    db, brand, runtime
):
    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool("generate_video", _video_args(brand))

    assert result.isError
    assert "NO_ACTIVE_KEY: This Brand has no active Gemini Provider Key." in result.content[0].text
    assert "ask the User to do it there" in result.content[0].text
    assert db.rows("generations") == []


@pytest.mark.asyncio
async def test_a_key_that_cannot_make_videos_is_a_tool_error_saying_what_the_user_must_do(
    db, video_brand, runtime
):
    for key in db.rows("provider_keys"):
        key["no_video_access_at"] = ago(minutes=5)

    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool("generate_video", _video_args(video_brand))

    assert result.isError
    assert result.content[0].text.endswith(
        "VIDEO_NOT_AVAILABLE: This Brand's Gemini key can't make videos. Turn on billing for "
        "its project in AI Studio. Then click Check again on the Brand's Generate page. Only "
        "the User can do this: ask them to, then try again."
    )
    assert db.rows("generations") == []


@pytest.mark.asyncio
@pytest.mark.parametrize("logo_mode", ["watermark", "both"])
async def test_stamping_a_video_without_a_logo_is_a_tool_error(
    db, video_brand, runtime, logo_mode
):
    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool(
            "generate_video", _video_args(video_brand, logo_mode=logo_mode)
        )

    assert result.isError
    assert "LOGO_REQUIRED" in result.content[0].text
    assert "ask the User to do it there" in result.content[0].text
    assert db.rows("generations") == []


@pytest.mark.asyncio
async def test_images_and_videos_in_progress_share_one_cap(db, video_brand, runtime):
    async with connect_agent(db, ALICE, runtime) as agent:
        for _ in range(2):
            assert not (await agent.call_tool("generate_image", _generate_args(video_brand))).isError
        assert not (await agent.call_tool("generate_video", _video_args(video_brand))).isError
        result = await agent.call_tool("generate_video", _video_args(video_brand))

    assert result.isError
    assert "GENERATION_LIMIT_REACHED" in result.content[0].text
    assert "Wait for one to finish" in result.content[0].text
    assert len(db.rows("generations")) == 3


# Following a running Generation


@pytest.mark.asyncio
async def test_get_generation_returns_the_current_state_when_the_wait_runs_out(db, brand, runtime):
    running = db.add_generation(
        brand["id"], status="processing", image_path=None, completed_at=None
    )

    async with connect_agent(db, ALICE, runtime) as agent:
        start = anyio.current_time()
        result = await agent.call_tool("get_generation", {"generation_id": running["id"]})
        waited = anyio.current_time() - start

    assert not result.isError
    assert result.structuredContent["status"] == "processing"
    assert [block.type for block in result.content] == ["text"]
    assert waited >= runtime.wait_seconds


@pytest.mark.asyncio
async def test_get_generation_returns_as_soon_as_the_generation_finishes(
    db, brand, background
):
    patient = GenerationRuntime(
        call_provider=provider_returning(png(1080, 1920)),
        run_in_background=background,
        wait_seconds=30,
        poll_interval_seconds=0.01,
    )

    async with connect_agent(db, ALICE, patient) as agent:
        started = await agent.call_tool("generate_image", _generate_args(brand))

        async def finish_soon():
            await anyio.sleep(0.1)
            await background.run_all()

        async with anyio.create_task_group() as tasks:
            tasks.start_soon(finish_soon)
            start = anyio.current_time()
            result = await agent.call_tool(
                "get_generation", {"generation_id": started.structuredContent["id"]}
            )
            waited = anyio.current_time() - start

    assert result.structuredContent["status"] == "succeeded"
    assert waited < 5


@pytest.mark.asyncio
async def test_provider_failure_shows_on_the_generation_with_its_reason(db, brand, background):
    async def refusing(_provider, **_kwargs):
        raise ProviderError("CONTENT_POLICY", "The Provider refused this prompt.")

    refused = GenerationRuntime(
        call_provider=refusing,
        run_in_background=background,
        wait_seconds=0.2,
        poll_interval_seconds=0.01,
    )

    async with connect_agent(db, ALICE, refused) as agent:
        started = await agent.call_tool("generate_image", _generate_args(brand))
        await background.run_all()
        result = await agent.call_tool(
            "get_generation", {"generation_id": started.structuredContent["id"]}
        )

    generation = result.structuredContent
    assert generation["status"] == "failed"
    assert generation["error_code"] == "CONTENT_POLICY"
    assert generation["image_url"] is None
    assert "failed. CONTENT_POLICY: The Provider refused this prompt." in result.content[0].text
    assert [block.type for block in result.content] == ["text"]


# Errors the Agent can act on


@pytest.mark.asyncio
async def test_missing_provider_key_is_a_tool_error_pointing_to_the_web_app(db, brand, runtime):
    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool("generate_image", _generate_args(brand, provider="gemini"))

    assert result.isError
    assert result.content[0].text.endswith(
        "NO_ACTIVE_KEY: This Brand has no active Gemini Provider Key. Add or activate one on "
        "the Brand's Keys page. Provider Keys are managed only in the Basar web app: ask the "
        "User to do it there, then try again."
    )
    assert db.rows("generations") == []


@pytest.mark.asyncio
async def test_watermark_without_a_logo_is_a_tool_error(db, brand, runtime):
    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool(
            "generate_image", _generate_args(brand, logo_mode="watermark")
        )

    assert result.isError
    assert result.content[0].text.endswith(
        "LOGO_REQUIRED: This Logo Mode stamps the Brand's Logo, and the Brand has no Logo. "
        "Upload one on the Brand's Settings page. Logos can be uploaded only in the Basar web "
        "app: ask the User to do it there, or use the none or prompt Logo Mode."
    )
    assert db.rows("generations") == []


@pytest.mark.asyncio
async def test_a_fourth_generation_in_progress_is_a_tool_error_saying_to_wait(db, brand, runtime):
    async with connect_agent(db, ALICE, runtime) as agent:
        for _ in range(3):
            assert not (await agent.call_tool("generate_image", _generate_args(brand))).isError
        result = await agent.call_tool("generate_image", _generate_args(brand))

    assert result.isError
    assert "GENERATION_LIMIT_REACHED" in result.content[0].text
    assert "Wait for one to finish" in result.content[0].text
    assert len(db.rows("generations")) == 3


# History


@pytest.mark.asyncio
async def test_list_generations_is_newest_first_and_includes_running_ones(db, brand, runtime):
    older = db.add_generation(brand["id"], created_at=ago(minutes=2))
    running = db.add_generation(
        brand["id"],
        status="pending",
        image_path=None,
        completed_at=None,
        created_at=ago(seconds=5),
    )

    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool("list_generations", {"brand_id": brand["id"]})

    page = result.structuredContent
    assert [g["id"] for g in page["generations"]] == [running["id"], older["id"]]
    assert page["generations"][0]["status"] == "pending"
    assert page["next_cursor"] is None


@pytest.mark.asyncio
async def test_list_generations_filters_by_provider_and_status(db, brand, runtime):
    wanted = db.add_generation(
        brand["id"], provider="gemini", status="failed", image_path=None,
        error_code="TIMEOUT", error_message="Took too long",
    )
    db.add_generation(brand["id"], provider="gemini", status="succeeded")
    db.add_generation(
        brand["id"], provider="openai", status="failed", image_path=None,
        error_code="TIMEOUT", error_message="Took too long",
    )

    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool(
            "list_generations", {"brand_id": brand["id"], "provider": "gemini", "status": "failed"}
        )

    assert [g["id"] for g in result.structuredContent["generations"]] == [wanted["id"]]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["image", "video"])
async def test_list_generations_filters_by_kind(db, video_brand, runtime, kind):
    made = {
        "image": db.add_generation(video_brand["id"]),
        "video": db.add_generation(
            video_brand["id"], kind="video", provider="gemini", image_path=None,
            platform_preset="instagram_reel",
        ),
    }

    async with connect_agent(db, ALICE, runtime) as agent:
        result = await agent.call_tool(
            "list_generations", {"brand_id": video_brand["id"], "kind": kind}
        )

    assert [g["id"] for g in result.structuredContent["generations"]] == [made[kind]["id"]]


@pytest.mark.asyncio
async def test_list_generations_pages_with_the_cursor(db, brand, runtime):
    made = [db.add_generation(brand["id"], created_at=ago(minutes=n)) for n in range(30)]

    async with connect_agent(db, ALICE, runtime) as agent:
        first = await agent.call_tool("list_generations", {"brand_id": brand["id"]})
        second = await agent.call_tool(
            "list_generations",
            {"brand_id": brand["id"], "cursor": first.structuredContent["next_cursor"]},
        )

    ids = [g["id"] for g in first.structuredContent["generations"]]
    ids += [g["id"] for g in second.structuredContent["generations"]]
    assert ids == [g["id"] for g in made]
    assert second.structuredContent["next_cursor"] is None


@pytest.mark.asyncio
async def test_delete_generation_removes_it_and_its_stored_image(db, brand, runtime):
    generation = db.add_generation(brand["id"])

    async with connect_agent(db, ALICE, runtime) as agent:
        deleted = await agent.call_tool("delete_generation", {"generation_id": generation["id"]})
        read = await agent.call_tool("get_generation", {"generation_id": generation["id"]})

    assert not deleted.isError
    assert db.rows("generations") == []
    assert generation["image_path"] not in db.objects
    assert read.isError
    assert "GENERATION_NOT_FOUND" in read.content[0].text


@pytest.mark.asyncio
async def test_deleting_a_running_video_asks_google_to_stop_it(
    db, video_brand, runtime, background, omni
):
    class Restart(BaseException):
        """The process ends once Google has accepted the video."""

    def restart(_interaction_id):
        raise Restart

    omni.on_get = restart

    async with connect_agent(db, ALICE, runtime) as agent:
        tools = {tool.name: tool.description for tool in (await agent.list_tools()).tools}
        started = await agent.call_tool("generate_video", _video_args(video_brand))
        with pytest.raises(Restart):
            await background.run_all()
        deleted = await agent.call_tool(
            "delete_generation", {"generation_id": started.structuredContent["id"]}
        )
        await background.run_all()

    assert not deleted.isError
    assert db.rows("generations") == []
    assert omni.cancel_requests == ["int_1"]
    assert "asks Google to stop" in tools["delete_generation"]


# Ownership


@pytest.mark.asyncio
async def test_another_users_brand_and_generation_read_as_not_found_in_every_tool(db, runtime):
    bobs_brand = db.add_brand(BOB.id, "Bob's")
    db.add_active_key(bobs_brand["id"], "openai")
    db.add_active_key(bobs_brand["id"], "gemini")
    bobs_generation = db.add_generation(bobs_brand["id"])

    async with connect_agent(db, ALICE, runtime) as agent:
        brand_calls = {
            "generate_image": _generate_args(bobs_brand),
            "generate_video": _video_args(bobs_brand),
            "list_generations": {"brand_id": bobs_brand["id"]},
        }
        generation_calls = {
            "get_generation": {"generation_id": bobs_generation["id"]},
            "delete_generation": {"generation_id": bobs_generation["id"]},
        }
        brand_results = [await agent.call_tool(n, a) for n, a in brand_calls.items()]
        generation_results = [await agent.call_tool(n, a) for n, a in generation_calls.items()]

    for result in brand_results:
        assert result.isError
        assert "BRAND_NOT_FOUND: Brand not found" in result.content[0].text
    for result in generation_results:
        assert result.isError
        assert "GENERATION_NOT_FOUND: Generation not found" in result.content[0].text
    assert len(db.rows("generations")) == 1
    assert bobs_generation["image_path"] in db.objects
