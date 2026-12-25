"""Typed domain errors raised by the service layer.

Service functions raise these instead of HTTP errors. Each adapter (the web
routes and the MCP tools) maps them to its own error shape. Every error carries
a stable `code` and a message a User or Agent can act on.
"""

from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError

from app.services.presets import PROVIDER_LABELS


class DomainError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class NotFoundError(DomainError):
    """The thing is missing, or belongs to another User; the two look the same."""


class BrandNotFoundError(NotFoundError):
    def __init__(self):
        super().__init__("BRAND_NOT_FOUND", "Brand not found")


class GenerationNotFoundError(NotFoundError):
    def __init__(self):
        super().__init__("GENERATION_NOT_FOUND", "Generation not found")


class InvalidInputError(DomainError):
    def __init__(self, message: str):
        super().__init__("VALIDATION_ERROR", message)


class ConflictError(DomainError):
    pass


class LogoRequiredError(DomainError):
    def __init__(self):
        super().__init__(
            "LOGO_REQUIRED",
            "This Logo Mode stamps the Brand's Logo, and the Brand has no Logo. "
            "Upload one on the Brand's Settings page.",
        )


class MissingProviderKeyError(DomainError):
    def __init__(self, provider: str):
        super().__init__(
            "NO_ACTIVE_KEY",
            f"This Brand has no active {PROVIDER_LABELS[provider]} Provider Key. "
            "Add or activate one on the Brand's Keys page.",
        )


class NoVideoAccessError(DomainError):
    """The Brand's Gemini Provider Key is flagged: an earlier video showed it can't make any."""

    def __init__(self):
        super().__init__(
            "VIDEO_NOT_AVAILABLE",
            "This Brand's Gemini key can't make videos. Turn on billing for its project in "
            "AI Studio. Then click Check again on the Brand's Generate page.",
        )


class GenerationLimitReachedError(DomainError):
    """The User already has as many Generations in progress as they may have at once."""

    def __init__(self, limit: int):
        super().__init__(
            "GENERATION_LIMIT_REACHED",
            f"You already have {limit} Generations in progress. "
            "Wait for one to finish, then try again.",
        )


class StorageFailedError(DomainError):
    """Stored data could not be changed; the caller may retry."""


def parse_input[ModelT: BaseModel](model: type[ModelT], value: ModelT | dict) -> ModelT:
    """Validate raw input against `model`, raising InvalidInputError on the first problem.

    The message names the field and the rule it broke ("colors: Invalid hex
    color: red"), so a caller can fix that field and retry.
    """
    if isinstance(value, model):
        return value
    try:
        return model.model_validate(value)
    except PydanticValidationError as exc:
        raise InvalidInputError(_first_message(exc)) from exc


def _first_message(exc: PydanticValidationError) -> str:
    error = exc.errors()[0]
    original = (error.get("ctx") or {}).get("error")
    rule = str(original) if isinstance(original, ValueError) else error["msg"]
    field = ".".join(str(part) for part in error.get("loc", ()))
    return f"{field}: {rule}" if field else rule
