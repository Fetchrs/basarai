import base64
import json

import httpx
import pytest

from app.services.providers.base import ProviderError
from app.services.providers.gemini_omni import (
    GeminiOmni,
    InlineImage,
    InputRefusedError,
)


def _answering(status: int, body: dict, seen: list | None = None) -> GeminiOmni:
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body)

    return GeminiOmni(transport=httpx.MockTransport(handle))


async def _create(omni: GeminiOmni, **images: InlineImage) -> str:
    return await omni.create(
        api_key="key-1",
        model="gemini-omni-1.2-flash",
        prompt="A cosy café",
        aspect_ratio="9:16",
        length_seconds=8,
        **images,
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


FREE_PLAN = (
    "Rate limit exceeded for model gemini-omni-1.2-flash (limit: 0 input tokens per minute "
    "on Free Tier). Please upgrade your tier at https://aistudio.google.com/rate-limit."
)


@pytest.mark.asyncio
async def test_create_waits_240_seconds_for_google_to_answer():
    seen = []

    await _create(_answering(200, {"id": "int_1", "status": "in_progress"}, seen))

    assert seen[0].extensions["timeout"]["read"] == 240


@pytest.mark.asyncio
async def test_create_shows_the_logo_before_the_prompt():
    seen = []
    omni = _answering(200, {"id": "int_1", "status": "in_progress"}, seen)

    await _create(omni, logo=InlineImage(b"logo-bytes", "image/webp"))

    [request] = seen
    assert json.loads(request.content)["input"] == [
        {"type": "image", "data": "bG9nby1ieXRlcw==", "mime_type": "image/webp"},
        {"type": "text", "text": "A cosy café"},
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("logo", "logo_parts"),
    [
        (None, []),
        (
            InlineImage(b"logo-bytes", "image/webp"),
            [{"type": "image", "data": "bG9nby1ieXRlcw==", "mime_type": "image/webp"}],
        ),
    ],
    ids=["alone", "with the Logo"],
)
async def test_create_sends_the_start_image_before_everything_else(logo, logo_parts):
    seen = []
    omni = _answering(200, {"id": "int_1", "status": "in_progress"}, seen)

    await _create(omni, start_image=InlineImage(b"first-frame", "image/png"), logo=logo)

    [request] = seen
    assert json.loads(request.content)["input"] == [
        {"type": "image", "data": "Zmlyc3QtZnJhbWU=", "mime_type": "image/png"},
        *logo_parts,
        {"type": "text", "text": "A cosy café"},
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "google_code", "refused"),
    [
        (400, "invalid_request", True),
        (400, "content_blocked", True),
        (400, "image_safety", True),
        (400, "failed_precondition", False),
        (401, "invalid_request", False),
        (429, "too_many_requests", False),
        (503, "unavailable", False),
    ],
)
async def test_only_a_request_refused_for_its_input_is_an_input_refusal(
    status, google_code, refused
):
    omni = _answering(status, {"error": {"code": google_code, "message": "No"}})

    with pytest.raises(ProviderError) as raised:
        await _create(omni)

    assert isinstance(raised.value, InputRefusedError) == refused


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "google_code", "message", "code", "says"),
    [
        (400, "content_blocked", "Input blocked: real people", "CONTENT_POLICY", "blocked this prompt"),
        (400, "recitation", "No", "CONTENT_POLICY", "blocked this prompt"),
        (429, "too_many_requests", FREE_PLAN, "VIDEO_NOT_AVAILABLE", "Turn on billing"),
        (429, "quota_exceeded", "Quota exceeded, limit: 0", "VIDEO_NOT_AVAILABLE", "Turn on billing"),
        (429, "rate_limit_exceeded", "10 of 10 requests", "RATE_LIMITED", "spending or usage limit"),
        (429, "RESOURCE_EXHAUSTED", "Spend cap reached", "RATE_LIMITED", "spending or usage limit"),
        (402, "payment_required", "No credit left", "RATE_LIMITED", "spending or usage limit"),
        (404, "model_not_found", "No such model", "MODEL_RETIRED", "retired the video model"),
        (400, "invalid_request", "Safety margin is not allowed", "PROVIDER_CLIENT_ERROR", "rejected this request"),
        (401, "unauthorized", "Bad key", "INVALID_KEY", "key was rejected"),
        (503, "unavailable", "Overloaded", "PROVIDER_SERVER_ERROR", "temporarily unavailable"),
    ],
    ids=[
        "blocked prompt", "blocked for another reason", "free plan", "limit of zero", "rate limit",
        "spend cap", "no prepaid credit", "retired model", "bad parameter", "bad key", "outage",
    ],
)
async def test_a_refused_create_has_its_code_and_the_video_message(
    status, google_code, message, code, says
):
    omni = _answering(status, {"error": {"code": google_code, "message": message}})

    with pytest.raises(ProviderError) as raised:
        await _create(omni)

    assert raised.value.code == code
    assert says in raised.value.user_message


@pytest.mark.asyncio
async def test_a_refusal_that_is_not_json_still_has_a_code():
    page = GeminiOmni(
        transport=httpx.MockTransport(lambda _request: httpx.Response(429, text="<html>Slow down"))
    )

    with pytest.raises(ProviderError) as raised:
        await _create(page)

    assert raised.value.code == "RATE_LIMITED"


@pytest.mark.asyncio
async def test_an_interaction_google_no_longer_has_is_not_a_retired_model():
    omni = _answering(404, {"error": {"code": "not_found", "message": "No such interaction"}})

    with pytest.raises(ProviderError) as raised:
        await omni.get(api_key="key-1", interaction_id="int_1")

    assert raised.value.code == "PROVIDER_CLIENT_ERROR"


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
        ({"status": "failed", "errors": [{"code": "SAFETY", "message": "No"}]}, "CONTENT_POLICY"),
        ({"status": "failed", "errors": [{"code": "RESOURCE_EXHAUSTED", "message": "Spent"}]}, "RATE_LIMITED"),
        ({"status": "failed", "errors": [{"code": "quota_exceeded", "message": "Spent"}]}, "RATE_LIMITED"),
        ({"status": "failed", "errors": [{"code": "RESOURCE_EXHAUSTED", "message": FREE_PLAN}]}, "VIDEO_NOT_AVAILABLE"),
        ({"status": "failed", "errors": [{"code": "model_not_found", "message": "Gone"}]}, "MODEL_RETIRED"),
        ({"status": "failed"}, "PROVIDER_SERVER_ERROR"),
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
