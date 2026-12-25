import httpx

ERROR_USER_MESSAGES: dict[str, str] = {
    "INVALID_KEY":           "Your provider key was rejected. Please check your keys.",
    "RATE_LIMITED":          "The provider is currently rate-limiting your account. Please try again in a moment.",
    "CONTENT_POLICY":        "The provider refused this prompt due to its content policy. Please try a different description.",
    "TIMEOUT":               "The request took too long to complete. Please try again.",
    "NETWORK":               "Could not reach the provider. Please check your connection and try again.",
    "EMPTY_RESPONSE":        "The provider returned no image. Please try again.",
    "OUT_OF_CREDITS":        "Your OpenRouter account is out of credits. Add more at https://openrouter.ai/credits, then try again.",
    "SPENDING_LIMIT_REACHED": "This OpenRouter key reached a spending limit. Raise the limit in your OpenRouter settings, or use another key.",
    "PROVIDER_CLIENT_ERROR": "The provider rejected this request. Please try again or adjust your prompt.",
    "PROVIDER_SERVER_ERROR": "The provider service is temporarily unavailable. Please try again.",
}

# What a User reads when a video fails. Codes that say the same for both kinds keep the
# image wording.
VIDEO_ERROR_MESSAGES: dict[str, str] = {
    **ERROR_USER_MESSAGES,
    "CONTENT_POLICY":        "Google blocked this prompt. Videos can't show real people's names or likenesses. Change the prompt and try again. You weren't charged.",
    "VIDEO_NOT_AVAILABLE":   "This Gemini key can't make videos. Free-plan keys have no video access. Turn on billing for its project in AI Studio.",
    "RATE_LIMITED":          "Google stopped this video. Your key hit its spending or usage limit. Try again later, or raise the limit in AI Studio.",
    "MODEL_RETIRED":         "Video is temporarily unavailable. Google retired the video model Basar uses. Basar is moving to the new one.",
    "EMPTY_RESPONSE":        "The provider returned no video. Please try again.",
    "TIMEOUT":               "This video took too long. Google didn't finish it within 10 minutes. Basar cancelled it. Try again.",
    "INTERRUPTED":           "This video was interrupted. Basar restarted before Google accepted it. Try again.",
    "STORAGE_FAILED":        "Basar couldn't save this video. Google made it, but copying it into Basar failed 3 times. Try again.",
    "START_IMAGE_DELETED":   "This video didn't start. Its Start Image was deleted first. Choose another Start Image, then try again. You weren't charged.",
    "NO_ACTIVE_KEY":         "Basar couldn't collect this video from Google. This Brand no longer has an active Gemini Provider Key. Add or activate one on the Brand's Keys page, then try again.",
}
# Also TIMEOUT, for a video that never got its 10 minutes.
VIDEO_CREATE_TIMEOUT_MESSAGE = "This video didn't start. Google took too long to accept it. Try again."
# Also NO_ACTIVE_KEY, for a key that is there without its secret.
VIDEO_KEY_UNREADABLE_MESSAGE = "This video didn't start. Basar can't read this Brand's Gemini Provider Key. Add the key again on the Brand's Keys page, then try again. You weren't charged."
# Also LOGO_REQUIRED, for a Logo that was there when the video was asked for.
VIDEO_LOGO_DELETED_MESSAGE = "This video didn't start. The Brand's Logo was deleted first. Upload a Logo on the Brand's Settings page, or choose another Logo Mode. You weren't charged."


def is_content_refusal(provider_text: str) -> bool:
    """Whether a Provider's error text says it refused the prompt for what it asks."""
    text = provider_text.lower()
    return "policy" in text or "safety" in text or "blocked" in text


def classify_provider_error(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, httpx.TimeoutException):
        return ("TIMEOUT", ERROR_USER_MESSAGES["TIMEOUT"])

    if isinstance(exc, (httpx.ConnectError, httpx.ReadError, httpx.WriteError, httpx.RemoteProtocolError)):
        return ("NETWORK", ERROR_USER_MESSAGES["NETWORK"])

    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status == 401:
            return ("INVALID_KEY", ERROR_USER_MESSAGES["INVALID_KEY"])
        if status == 403:
            body = exc.response.text.lower() if exc.response is not None else ""
            if (
                "api key" in body
                or "permission" in body
                or "credential" in body
            ):
                return ("INVALID_KEY", ERROR_USER_MESSAGES["INVALID_KEY"])
            return ("PROVIDER_CLIENT_ERROR", ERROR_USER_MESSAGES["PROVIDER_CLIENT_ERROR"])
        if status == 429:
            return ("RATE_LIMITED", ERROR_USER_MESSAGES["RATE_LIMITED"])
        if status in (400, 422):
            if is_content_refusal(exc.response.text):
                return ("CONTENT_POLICY", ERROR_USER_MESSAGES["CONTENT_POLICY"])
            return ("PROVIDER_CLIENT_ERROR", ERROR_USER_MESSAGES["PROVIDER_CLIENT_ERROR"])
        if 400 <= status < 500:
            return ("PROVIDER_CLIENT_ERROR", ERROR_USER_MESSAGES["PROVIDER_CLIENT_ERROR"])
        if 500 <= status < 600:
            return ("PROVIDER_SERVER_ERROR", ERROR_USER_MESSAGES["PROVIDER_SERVER_ERROR"])

    return ("PROVIDER_SERVER_ERROR", ERROR_USER_MESSAGES["PROVIDER_SERVER_ERROR"])
