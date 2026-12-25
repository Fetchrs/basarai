"""Gemini Omni: makes videos through Google's Interactions API.

`create` starts a video and returns its interaction id, `get` says how it is doing,
`download` returns the finished MP4, `cancel` stops a running one. Google keeps the
interaction, so all but `create` work from any process that knows the id. Every
failure surfaces as ProviderError.
"""

import base64
import logging
from dataclasses import dataclass
from typing import Literal

import httpx

from app.config import settings
from app.services.error_mapping import VIDEO_ERROR_MESSAGES, classify_provider_error
from app.services.providers.base import ProviderError

logger = logging.getLogger(__name__)

INTERACTIONS_URL = f"{settings.GOOGLE_API_URL}/v1beta/interactions"
REQUEST_TIMEOUT_SECONDS = 120.0
# Google takes seconds to accept a prompt, and minutes when an image comes with it.
CREATE_TIMEOUT_SECONDS = 240.0

# Google's own codes, in lower case: it spells some of them both ways.
_BLOCKED_CODES = {
    "content_blocked", "safety", "jailbreak", "prohibited_content", "blocklist", "recitation",
    "spii", "language", "image_safety", "image_prohibited_content", "image_recitation",
    "image_other",
}
_LIMIT_CODES = {
    "resource_exhausted", "rate_limit_exceeded", "quota_exceeded", "too_many_requests",
    "payment_required",
}
# A key with no video access is refused like a rate limit; only the message tells them apart.
_NO_VIDEO_ACCESS_MARKS = ("limit: 0", "Free Tier")


@dataclass(frozen=True)
class Interaction:
    status: Literal["in_progress", "completed", "failed"]
    # Why it failed; None unless `status` is failed.
    error: ProviderError | None = None


@dataclass(frozen=True)
class InlineImage:
    data: bytes
    mime_type: str


class InputRefusedError(ProviderError):
    """Google refused the prompt or an image sent with it; its answer doesn't say which."""


class GeminiOmni:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self._transport = transport

    async def create(
        self,
        *,
        api_key: str,
        model: str,
        prompt: str,
        aspect_ratio: str,
        length_seconds: int,
        start_image: InlineImage | None = None,
        logo: InlineImage | None = None,
    ) -> str:
        """Start a 720p video; returns the interaction id while Google makes it.

        `start_image` becomes the video's first frame, center-cropped to its shape.
        `logo` is shown to the model as a reference image. When Google refuses what it
        was sent, this raises InputRefusedError.
        """
        images = [_image_part(image) for image in (start_image, logo) if image is not None]
        logger.info(
            "gemini_omni create: model=%s aspect_ratio=%s length_seconds=%d",
            model, aspect_ratio, length_seconds,
        )
        interaction = await self._request(
            "POST",
            INTERACTIONS_URL,
            api_key,
            timeout=CREATE_TIMEOUT_SECONDS,
            json={
                "model": model,
                "input": [*images, _text_part(prompt)] if images else prompt,
                "response_format": {
                    "type": "video",
                    "aspect_ratio": aspect_ratio,
                    "resolution": "720p",
                    "duration": f"{length_seconds}s",
                },
                "background": True,
                "store": True,
            },
        )
        return interaction["id"]

    async def get(self, *, api_key: str, interaction_id: str) -> Interaction:
        body = await self._request("GET", f"{INTERACTIONS_URL}/{interaction_id}", api_key)
        status = body["status"]
        if status in ("in_progress", "completed"):
            return Interaction(status)
        # Google has more ways to stop (cancelled, incomplete, ...); none makes a video.
        logger.warning(
            "gemini_omni stopped: interaction_id=%s status=%s errors=%s",
            interaction_id, status, body.get("errors"),
        )
        return Interaction("failed", _video_error(_code_of_failed_interaction(body)))

    async def download(self, *, api_key: str, interaction_id: str) -> bytes:
        """The MP4 of a completed interaction."""
        body = await self._request("GET", f"{INTERACTIONS_URL}/{interaction_id}", api_key)
        for step in body.get("steps") or []:
            if step.get("type") != "model_output":
                continue
            for part in step.get("content") or []:
                if part.get("type") == "video" and part.get("data"):
                    return base64.b64decode(part["data"])
        raise _video_error("EMPTY_RESPONSE")

    async def cancel(self, *, api_key: str, interaction_id: str) -> None:
        """Ask Google to stop a running interaction; a finished one may refuse."""
        await self._request("POST", f"{INTERACTIONS_URL}/{interaction_id}/cancel", api_key)

    async def _request(self, method: str, url: str, api_key: str, **kwargs) -> dict:
        try:
            async with httpx.AsyncClient(
                transport=self._transport, timeout=REQUEST_TIMEOUT_SECONDS
            ) as http:
                response = await http.request(
                    method, url, headers={"x-goog-api-key": api_key}, **kwargs
                )
                response.raise_for_status()
                return response.json()
        except Exception as exc:
            # Only the create call names the model; the others name an interaction.
            code = _code_of(exc, creating=url == INTERACTIONS_URL)
            error = InputRefusedError if _is_input_refusal(exc) else ProviderError
            raise error(code, VIDEO_ERROR_MESSAGES[code]) from exc


def _video_error(code: str) -> ProviderError:
    return ProviderError(code, VIDEO_ERROR_MESSAGES[code])


def _code_of(exc: Exception, *, creating: bool) -> str:
    """The Basar error code of a request to Google that failed."""
    if isinstance(exc, httpx.HTTPStatusError):
        status, google_code = exc.response.status_code, _google_code(exc.response)
        if status == 429:
            return _limit_code(exc.response.text)
        if status == 402:
            return "RATE_LIMITED"
        if status == 404 and creating:
            return "MODEL_RETIRED"
        if status == 400 and google_code:
            return "CONTENT_POLICY" if google_code in _BLOCKED_CODES else "PROVIDER_CLIENT_ERROR"
    code, _ = classify_provider_error(exc)
    return code


def _code_of_failed_interaction(body: dict) -> str:
    """The Basar error code of a video Google accepted and then did not make."""
    errors = body.get("errors") or []
    google_codes = {str(error.get("code")).lower() for error in errors}
    messages = " ".join(str(error.get("message")) for error in errors)
    if google_codes & _BLOCKED_CODES:
        return "CONTENT_POLICY"
    if "model_not_found" in google_codes:
        return "MODEL_RETIRED"
    if google_codes & _LIMIT_CODES:
        return _limit_code(messages)
    return "PROVIDER_SERVER_ERROR"


def _limit_code(message: str) -> str:
    no_access = any(mark in message for mark in _NO_VIDEO_ACCESS_MARKS)
    return "VIDEO_NOT_AVAILABLE" if no_access else "RATE_LIMITED"


def _is_input_refusal(exc: Exception) -> bool:
    if not isinstance(exc, httpx.HTTPStatusError) or exc.response.status_code != 400:
        return False
    return _google_code(exc.response) in {"invalid_request", *_BLOCKED_CODES}


def _image_part(image: InlineImage) -> dict:
    return {
        "type": "image",
        "data": base64.b64encode(image.data).decode(),
        "mime_type": image.mime_type,
    }


def _text_part(text: str) -> dict:
    return {"type": "text", "text": text}


def _google_code(response: httpx.Response) -> str | None:
    """Google's code for an HTTP error, or None when the body isn't its usual JSON."""
    try:
        return response.json()["error"]["code"].lower()
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
