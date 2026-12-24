"""Gemini Omni: makes videos through Google's Interactions API.

`create` starts a video and returns its interaction id, `get` says how it is doing,
`download` returns the finished MP4. Google keeps the interaction, so the last two
work from any process that knows the id. Every failure surfaces as ProviderError.
"""

import base64
import logging
from dataclasses import dataclass
from typing import Literal

import httpx

from app.services.error_mapping import (
    ERROR_USER_MESSAGES,
    classify_provider_error,
    is_content_refusal,
)
from app.services.providers.base import ProviderError

logger = logging.getLogger(__name__)

INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
REQUEST_TIMEOUT_SECONDS = 120.0

# Google's own codes, in lower case, for a request it won't make a video of.
_BLOCKED_CODES = {
    "content_blocked", "safety", "jailbreak", "prohibited_content", "blocklist", "recitation",
    "spii", "language", "image_safety", "image_prohibited_content", "image_recitation",
    "image_other",
}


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
        logo: InlineImage | None = None,
    ) -> str:
        """Start a 720p video; returns the interaction id while Google makes it.

        `logo` is shown to the model as a reference image. When Google refuses what it
        was sent, this raises InputRefusedError.
        """
        logger.info(
            "gemini_omni create: model=%s aspect_ratio=%s length_seconds=%d",
            model, aspect_ratio, length_seconds,
        )
        interaction = await self._request(
            "POST",
            INTERACTIONS_URL,
            api_key,
            json={
                "model": model,
                "input": prompt if logo is None else [_image_part(logo), _text_part(prompt)],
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
        code = (
            "CONTENT_POLICY"
            if is_content_refusal(str(body.get("errors") or ""))
            else "PROVIDER_SERVER_ERROR"
        )
        return Interaction("failed", ProviderError(code, ERROR_USER_MESSAGES[code]))

    async def download(self, *, api_key: str, interaction_id: str) -> bytes:
        """The MP4 of a completed interaction."""
        body = await self._request("GET", f"{INTERACTIONS_URL}/{interaction_id}", api_key)
        for step in body.get("steps") or []:
            if step.get("type") != "model_output":
                continue
            for part in step.get("content") or []:
                if part.get("type") == "video" and part.get("data"):
                    return base64.b64decode(part["data"])
        raise ProviderError(
            "EMPTY_RESPONSE", "The provider returned no video. Please try again."
        )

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
            code, user_message = classify_provider_error(exc)
            error = InputRefusedError if _is_input_refusal(exc) else ProviderError
            raise error(code, user_message) from exc


def _image_part(image: InlineImage) -> dict:
    return {
        "type": "image",
        "data": base64.b64encode(image.data).decode(),
        "mime_type": image.mime_type,
    }


def _text_part(text: str) -> dict:
    return {"type": "text", "text": text}


def _is_input_refusal(exc: Exception) -> bool:
    if not isinstance(exc, httpx.HTTPStatusError) or exc.response.status_code != 400:
        return False
    return _google_code(exc.response) in {"invalid_request", *_BLOCKED_CODES}


def _google_code(response: httpx.Response) -> str | None:
    """Google's code for an HTTP error, or None when the body isn't its usual JSON."""
    try:
        return response.json()["error"]["code"].lower()
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
