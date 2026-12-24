"""Turns service-layer domain errors into the web API's HTTP error shape."""

from contextlib import contextmanager
from uuid import UUID, uuid4

from fastapi import HTTPException

from app.core.auth import User
from app.core.supabase import get_service_client
from app.services import brands as brand_service
from app.services.errors import (
    ConflictError,
    DomainError,
    GenerationLimitReachedError,
    InvalidInputError,
    LogoRequiredError,
    MissingProviderKeyError,
    NotFoundError,
    NoVideoAccessError,
    StorageFailedError,
)

_HTTP_STATUS: dict[type[DomainError], int] = {
    NotFoundError: 404,
    InvalidInputError: 400,
    LogoRequiredError: 400,
    MissingProviderKeyError: 400,
    NoVideoAccessError: 400,
    ConflictError: 409,
    GenerationLimitReachedError: 429,
    StorageFailedError: 502,
}


def error_response(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"error": {"code": code, "message": message, "request_id": str(uuid4())}},
    )


def http_error(exc: DomainError) -> HTTPException:
    status_code = next(
        (_HTTP_STATUS[cls] for cls in type(exc).__mro__ if cls in _HTTP_STATUS), 500
    )
    return error_response(status_code, exc.code, exc.message)


@contextmanager
def domain_errors_as_http():
    try:
        yield
    except DomainError as exc:
        raise http_error(exc) from exc


def owned_brand_or_404(brand_id: UUID, user: User) -> brand_service.OwnedBrand:
    with domain_errors_as_http():
        return brand_service.get_owned_brand(get_service_client(), user, brand_id)
