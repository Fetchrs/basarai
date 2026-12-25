"""OpenRouter as a Provider: the key check, the image, and what a User reads when it says no.

The answers are the ones OpenRouter documents, served by a local server in its place.
"""

import base64
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image

from app.config import settings
from app.core.auth import User
from app.services import brands, generations
from app.services.provider_validation import validate_provider_key
from tests.fakes import FakeBackground, FakeSupabase, png

ALICE = User(id="user-alice", email="alice@example.com")
KEY = "sk-or-v1-test"


class FakeOpenRouter:
    """Gives `status` and `body` to every request, and keeps the requests."""

    def __init__(self):
        self.status = 200
        self.body: dict = {}
        self.requests: list[dict] = []

    def refuse(self, status: int, message: str, **metadata) -> None:
        self.status = status
        self.body = {"error": {"code": status, "message": message, "metadata": metadata}}


@pytest.fixture
def openrouter(monkeypatch):
    fake = FakeOpenRouter()

    class Handler(BaseHTTPRequestHandler):
        def _answer(self):
            sent = self.rfile.read(int(self.headers.get("content-length", 0)))
            fake.requests.append({
                "route": f"{self.command} {self.path}",
                "authorization": self.headers.get("authorization"),
                "body": json.loads(sent) if sent else None,
            })
            self.send_response(fake.status)
            self.send_header("content-type", "application/json")
            self.send_header("x-generation-id", "gen-1")
            self.end_headers()
            self.wfile.write(json.dumps(fake.body).encode())

        do_GET = do_POST = _answer

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    monkeypatch.setattr(settings, "OPENROUTER_API_URL", f"http://127.0.0.1:{server.server_port}")
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield fake
    server.shutdown()
    thread.join()
    server.server_close()


@pytest.fixture
def db():
    return FakeSupabase()


async def _make_image(db, preset: str = "instagram_story") -> dict:
    """Make one image with OpenRouter from start to finish; returns the stored Generation."""
    row = db.add_brand(ALICE.id, "Acme")
    db.add_active_key(row["id"], "openrouter", secret=KEY)
    brand = brands.get_owned_brand(db, ALICE, row["id"])
    background = FakeBackground()
    started = await generations.start_generation(
        db,
        brand,
        {
            "prompt": "A cosy café at dawn",
            "provider": "openrouter",
            "platform_preset": preset,
            "logo_mode": "none",
        },
        run_in_background=background,
    )
    await background.run_all()
    return generations.get_generation(db, brand, started["id"])


# The key check


@pytest.mark.asyncio
async def test_a_key_openrouter_accepts_is_valid(openrouter):
    openrouter.body = {"data": {"label": "sk-or-v1-...", "limit_remaining": None}}

    assert await validate_provider_key("openrouter", KEY) == (True, None)
    # GET /key costs nothing.
    assert [(r["route"], r["authorization"]) for r in openrouter.requests] == [
        ("GET /api/v1/key", f"Bearer {KEY}")
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 403])
async def test_a_key_openrouter_refuses_is_invalid_with_its_reason(openrouter, status):
    openrouter.refuse(status, "User not found.")

    assert await validate_provider_key("openrouter", KEY) == (False, "User not found.")


@pytest.mark.asyncio
async def test_a_management_key_is_invalid_because_it_cannot_make_images(openrouter):
    openrouter.body = {"data": {"is_management_key": True}}

    valid, reason = await validate_provider_key("openrouter", KEY)

    assert valid is False
    assert "management key" in reason


@pytest.mark.asyncio
async def test_a_key_is_not_called_invalid_when_openrouter_is_down(openrouter):
    openrouter.refuse(502, "Bad gateway")

    valid, reason = await validate_provider_key("openrouter", KEY)

    assert valid is None
    assert reason


@pytest.mark.asyncio
async def test_a_failed_key_check_never_logs_the_key(openrouter, caplog):
    # httpx quotes a header it can't send, and the key is in that header.
    assert (await validate_provider_key("openrouter", "sk-or-\nsecret"))[0] is None

    assert "OpenRouter validation request failed" in caplog.text
    assert "secret" not in caplog.text


# The image


@pytest.mark.asyncio
async def test_an_image_comes_out_at_the_presets_size(openrouter, db):
    image = base64.b64encode(png(1440, 2560)).decode()
    openrouter.body = {"data": [{"b64_json": image, "media_type": "image/png"}]}

    made = await _make_image(db, "instagram_story")

    assert (made["status"], made["error_code"]) == ("succeeded", None)
    assert made["provider"] == "openrouter"
    assert made["model"] == "bytedance-seed/seedream-5-5"
    assert made["provider_request_id"] == "gen-1"
    assert Image.open(io.BytesIO(db.objects[made["image_path"]])).size == (1080, 1920)

    [request] = openrouter.requests
    assert request["route"] == "POST /api/v1/images"
    assert request["authorization"] == f"Bearer {KEY}"
    assert request["body"]["model"] == "bytedance-seed/seedream-5-5"
    assert request["body"]["aspect_ratio"] == "9:16"
    assert "A cosy café at dawn" in request["body"]["prompt"]


@pytest.mark.asyncio
async def test_an_answer_without_an_image_fails_the_generation(openrouter, db):
    openrouter.body = {"data": []}

    assert (await _make_image(db))["error_code"] == "EMPTY_RESPONSE"


# What a User reads when OpenRouter says no


@pytest.mark.asyncio
@pytest.mark.parametrize("metadata", [{}, {"limit_source": "openrouter_credits"}])
async def test_out_of_credits_says_so_and_where_to_add_more(openrouter, db, metadata):
    openrouter.refuse(402, "Insufficient credits.", **metadata)

    failed = await _make_image(db)

    assert failed["status"] == "failed"
    assert failed["error_code"] == "OUT_OF_CREDITS"
    assert "out of credits" in failed["error_message"]
    assert "https://openrouter.ai/credits" in failed["error_message"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "limit_source"),
    [
        (402, "openrouter_key_limit"),
        (403, "openrouter_key_limit"),
        (403, "openrouter_guardrail_budget"),
        (403, "openrouter_workspace_budget"),
    ],
)
async def test_a_spent_limit_is_not_called_out_of_credits(openrouter, db, status, limit_source):
    openrouter.refuse(status, "Limit exceeded.", limit_source=limit_source)

    failed = await _make_image(db)

    assert failed["error_code"] == "SPENDING_LIMIT_REACHED"
    assert "spending limit" in failed["error_message"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "message", "metadata", "code"),
    [
        (401, "User not found.", {}, "INVALID_KEY"),
        # Credits held by other requests in progress; they come back.
        (402, "Try again.", {"limit_source": "openrouter_in_flight_budget"}, "RATE_LIMITED"),
        (403, "Input was flagged.", {"reasons": ["violence"], "flagged_input": "x"}, "CONTENT_POLICY"),
        (403, "Declined.", {"error_type": "content_policy_violation"}, "CONTENT_POLICY"),
        (403, "Declined.", {"error_type": "refusal"}, "CONTENT_POLICY"),
        # The key is fine; a guardrail stopped the request.
        (403, "Blocked.", {"error_type": "permission_denied"}, "PROVIDER_CLIENT_ERROR"),
        (429, "Slow down.", {}, "RATE_LIMITED"),
        (502, "Bad gateway", {}, "PROVIDER_SERVER_ERROR"),
    ],
)
async def test_other_refusals_keep_the_codes_users_know(
    openrouter, db, status, message, metadata, code
):
    openrouter.refuse(status, message, **metadata)

    assert (await _make_image(db))["error_code"] == code


@pytest.mark.asyncio
async def test_a_flagged_prompt_stays_out_of_the_logs(openrouter, db, caplog):
    openrouter.refuse(403, "Input was flagged.", reasons=["x"], flagged_input="private words")

    await _make_image(db)

    assert "status=403" in caplog.text
    assert "private words" not in caplog.text
