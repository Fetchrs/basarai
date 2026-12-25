import logging

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# The checks log only the type of an httpx error: its text can quote the header with the key.


async def validate_openai_key(api_key: str) -> tuple[bool | None, str | None]:
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if resp.status_code == 200:
                return (True, None)
            if resp.status_code == 401:
                try:
                    message = resp.json()["error"]["message"]
                except ValueError:
                    message = "Invalid API key"
                return (False, message)
            return (False, f"Unexpected status code: {resp.status_code}")
    except httpx.TimeoutException:
        return (None, "Provider API timed out")
    except httpx.HTTPError as exc:
        logger.error("OpenAI validation request failed: %s", type(exc).__name__)
        return (None, "Provider API request failed")


async def validate_gemini_key(api_key: str) -> tuple[bool | None, str | None]:
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                f"{settings.GOOGLE_API_URL}/v1beta/models",
                headers={"x-goog-api-key": api_key},
                params={"pageSize": "1"},
            )
            if resp.status_code == 200:
                return (True, None)
            if resp.status_code in (400, 403):
                try:
                    data = resp.json()
                    message = data.get("error", {}).get("message", "Invalid API key")
                except ValueError:
                    message = "Invalid API key"
                return (False, message)
            return (False, f"Unexpected status code: {resp.status_code}")
    except httpx.TimeoutException:
        return (None, "Provider API timed out")
    except httpx.HTTPError as exc:
        logger.error("Gemini validation request failed: %s", type(exc).__name__)
        return (None, "Provider API request failed")


async def validate_openrouter_key(api_key: str) -> tuple[bool | None, str | None]:
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                f"{settings.OPENROUTER_API_URL}/api/v1/key",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if resp.status_code == 200:
                if resp.json()["data"].get("is_management_key"):
                    reason = (
                        "This is a management key, which can't make images. "
                        "Create a standard key in OpenRouter."
                    )
                    return (False, reason)
                return (True, None)
            if resp.status_code in (401, 403):
                try:
                    message = resp.json()["error"]["message"]
                except (ValueError, KeyError, TypeError):
                    message = "Invalid API key"
                return (False, message)
            return (None, f"Unexpected status code: {resp.status_code}")
    except httpx.TimeoutException:
        return (None, "Provider API timed out")
    except httpx.HTTPError as exc:
        logger.error("OpenRouter validation request failed: %s", type(exc).__name__)
        return (None, "Provider API request failed")


async def validate_provider_key(provider: str, api_key: str) -> tuple[bool | None, str | None]:
    logger.debug("Validating %s key", provider)
    if provider == "openai":
        return await validate_openai_key(api_key)
    if provider == "gemini":
        return await validate_gemini_key(api_key)
    if provider == "openrouter":
        return await validate_openrouter_key(api_key)
    return (False, f"Unsupported provider: {provider}")
