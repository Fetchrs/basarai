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

from app.services.error_mapping import (
    ERROR_USER_MESSAGES,
    classify_provider_error,
    is_content_refusal,
)
from app.services.providers.base import ProviderError

logger = logging.getLogger(__name__)

INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
REQUEST_TIMEOUT_SECONDS = 120.0
# Google takes seconds to accept a prompt, and minutes when an image comes with it.
CREATE_TIMEOUT_SECONDS = 240.0


@dataclass(frozen=True)
class Interaction:
    status: Literal["in_progress", "completed", "failed"]
    # Why it failed; None unless `status` is failed.
    error: ProviderError | None = None


class GeminiOmni:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self._transport = transport

    async def create(
        self, *, api_key: str, model: str, prompt: str, aspect_ratio: str, length_seconds: int
    ) -> str:
        """Start a 720p video; returns the interaction id while Google makes it."""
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
                "input": prompt,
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
            code, user_message = classify_provider_error(exc)
            raise ProviderError(code, user_message) from exc
