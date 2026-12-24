import base64
import json

import httpx
import pytest

from app.services.providers.base import ProviderError
from app.services.providers.gemini_omni import GeminiOmni


def _answering(status: int, body: dict, seen: list | None = None) -> GeminiOmni:
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body)

    return GeminiOmni(transport=httpx.MockTransport(handle))


async def _create(omni: GeminiOmni) -> str:
    return await omni.create(
        api_key="key-1",
        model="gemini-omni-1.2-flash",
        prompt="A cosy café",
        aspect_ratio="9:16",
        length_seconds=8,
    )


@pytest.mark.asyncio
async def test_create_asks_for_a_stored_720p_background_video():
    seen = []
    omni = _answering(200, {"id": "int_1", "status": "in_progress"}, seen)

    assert await _create(omni) == "int_1"

    [request] = seen
    assert request.headers["x-goog-api-key"] == "key-1"
    assert json.loads(request.content) == {
        "model": "gemini-omni-1.2-flash",
        "input": "A cosy café",
        "response_format": {
            "type": "video",
            "aspect_ratio": "9:16",
            "resolution": "720p",
            "duration": "8s",
        },
        "background": True,
        "store": True,
    }


@pytest.mark.asyncio
async def test_create_waits_240_seconds_for_google_to_answer():
    seen = []

    await _create(_answering(200, {"id": "int_1", "status": "in_progress"}, seen))

    assert seen[0].extensions["timeout"]["read"] == 240


@pytest.mark.asyncio
async def test_a_blocked_prompt_is_a_content_policy_error():
    omni = _answering(
        400, {"error": {"code": "content_blocked", "message": "Input blocked: public figure"}}
    )

    with pytest.raises(ProviderError) as raised:
        await _create(omni)

    assert raised.value.code == "CONTENT_POLICY"


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["in_progress", "completed"])
async def test_get_reports_a_video_that_is_running_or_done(status):
    omni = _answering(200, {"id": "int_1", "status": status})

    interaction = await omni.get(api_key="key-1", interaction_id="int_1")

    assert (interaction.status, interaction.error) == (status, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"status": "failed", "errors": [{"code": "internal", "message": "Oops"}]}, "PROVIDER_SERVER_ERROR"),
        ({"status": "failed", "errors": [{"code": "content_blocked", "message": "No"}]}, "CONTENT_POLICY"),
        ({"status": "cancelled"}, "PROVIDER_SERVER_ERROR"),
        ({"status": "incomplete"}, "PROVIDER_SERVER_ERROR"),
    ],
)
async def test_get_reports_every_other_ending_as_failed(body, code):
    interaction = await _answering(200, body).get(api_key="key-1", interaction_id="int_1")

    assert (interaction.status, interaction.error.code) == ("failed", code)


@pytest.mark.asyncio
async def test_download_returns_the_clip_of_the_model_output():
    clip = base64.b64encode(b"mp4-bytes").decode()
    omni = _answering(
        200,
        {
            "status": "completed",
            "steps": [
                {"type": "thought", "signature": "abc"},
                {
                    "type": "model_output",
                    "content": [{"type": "video", "mime_type": "video/mp4", "data": clip}],
                },
            ],
        },
    )

    assert await omni.download(api_key="key-1", interaction_id="int_1") == b"mp4-bytes"


@pytest.mark.asyncio
async def test_a_completed_interaction_without_a_clip_is_an_empty_response():
    omni = _answering(200, {"status": "completed", "steps": []})

    with pytest.raises(ProviderError) as raised:
        await omni.download(api_key="key-1", interaction_id="int_1")

    assert raised.value.code == "EMPTY_RESPONSE"


@pytest.mark.asyncio
async def test_cancel_asks_google_to_stop_the_interaction():
    seen = []
    omni = _answering(200, {"id": "int_1", "status": "cancelled"}, seen)

    await omni.cancel(api_key="key-1", interaction_id="int_1")

    [request] = seen
    assert (request.method, request.url.path) == ("POST", "/v1beta/interactions/int_1/cancel")
    assert request.headers["x-goog-api-key"] == "key-1"
    assert request.content == b""


@pytest.mark.asyncio
async def test_a_refused_cancel_is_a_provider_error():
    omni = _answering(400, {"error": {"code": "failed_precondition", "message": "Not running"}})

    with pytest.raises(ProviderError):
        await omni.cancel(api_key="key-1", interaction_id="int_1")
