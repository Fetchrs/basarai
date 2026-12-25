import base64
import logging

import httpx

from app.config import settings
from app.services.error_mapping import ERROR_USER_MESSAGES
from app.services.providers.base import ProviderError, ProviderResult

logger = logging.getLogger(__name__)

# `limit_source` in a refusal says which money ran out.
_SPENDING_LIMITS = {
    "openrouter_key_limit",
    "openrouter_guardrail_budget",
    "openrouter_workspace_budget",
}
# Credits held for the account's other running requests, which come back when those end.
_HELD_CREDITS = "openrouter_in_flight_budget"
_CONTENT_REFUSALS = {"content_policy_violation", "refusal"}


async def openrouter_generate(
    *,
    api_key: str,
    prompt: str,
    aspect_ratio: str,
    model: str,
) -> ProviderResult:
    logger.info("openrouter_generate: model=%s aspect_ratio=%s", model, aspect_ratio)
    async with httpx.AsyncClient(timeout=httpx.Timeout(120.0)) as client:
        response = await client.post(
            f"{settings.OPENROUTER_API_URL}/api/v1/images",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "prompt": prompt,
                "aspect_ratio": aspect_ratio,
                "resolution": "2K",
                "output_format": "png",
                "n": 1,
            },
        )
    request_id = response.headers.get("x-generation-id")
    if response.status_code >= 400:
        metadata = _error_metadata(response)
        # Not the whole body: a moderation answer quotes the prompt.
        logger.error(
            "openrouter_generate http error: status=%s request_id=%s limit_source=%s error_type=%s",
            response.status_code,
            request_id,
            metadata.get("limit_source"),
            metadata.get("error_type"),
        )
        refusal = _refusal(response.status_code, metadata)
        if refusal is not None:
            raise refusal
    response.raise_for_status()

    try:
        b64 = response.json()["data"][0]["b64_json"]
    except (KeyError, IndexError, TypeError) as e:
        raise ProviderError("EMPTY_RESPONSE", ERROR_USER_MESSAGES["EMPTY_RESPONSE"]) from e

    return ProviderResult(image_bytes=base64.b64decode(b64), request_id=request_id)


def _refusal(status: int, metadata: dict) -> ProviderError | None:
    """What OpenRouter's own 402 and 403 answers mean, or None for an ordinary HTTP error."""
    if status not in (402, 403):
        return None
    limit_source = metadata.get("limit_source")
    if limit_source in _SPENDING_LIMITS:
        code = "SPENDING_LIMIT_REACHED"
    elif limit_source == _HELD_CREDITS:
        code = "RATE_LIMITED"
    elif status == 402:
        code = "OUT_OF_CREDITS"
    elif metadata.get("error_type") in _CONTENT_REFUSALS or "flagged_input" in metadata:
        code = "CONTENT_POLICY"
    elif metadata.get("error_type") == "permission_denied":
        code = "PROVIDER_CLIENT_ERROR"
    else:
        return None
    return ProviderError(code, ERROR_USER_MESSAGES[code])


def _error_metadata(response: httpx.Response) -> dict:
    try:
        metadata = response.json()["error"]["metadata"]
    except (ValueError, KeyError, TypeError):
        return {}
    return metadata if isinstance(metadata, dict) else {}
