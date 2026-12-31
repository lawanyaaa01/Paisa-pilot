"""Turns every failure into the same JSON shape: {"error", "field", "message"}."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException

from app import errors
from app.schemas import ErrorResponse

logger = logging.getLogger(__name__)

STATUS_CODES: dict[type[errors.AppError], int] = {
    errors.InvalidInputError: 422,
    errors.AuthenticationError: 401,
    errors.NotFoundError: 404,
    errors.ConflictError: 409,
    errors.PayloadTooLargeError: 413,
    errors.UnsupportedFileError: 415,
    errors.RateLimitedError: 429,
    errors.ServiceUnavailableError: 503,
}
HTTP_ERROR_CODES = {404: "not_found", 405: "method_not_allowed"}


def error_response(
    status_code: int,
    code: str,
    message: str,
    field: str | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(error=code, field=field, message=message)
    return JSONResponse(body.model_dump(), status_code=status_code, headers=headers)


async def handle_app_error(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, errors.AppError)  # noqa: S101  # narrows the type for mypy
    headers = {}
    if isinstance(error, errors.RateLimitedError):
        headers["Retry-After"] = str(error.retry_after_seconds)
    if isinstance(error, errors.AuthenticationError):
        headers["WWW-Authenticate"] = "Bearer"
    return error_response(
        STATUS_CODES[type(error)], error.code, error.message, error.field, headers
    )


async def handle_validation_error(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)  # noqa: S101  # narrows the type for mypy
    first = error.errors()[0]
    field = ".".join(str(part) for part in first["loc"][1:]) or None
    message = first["msg"].removeprefix("Value error, ")
    return error_response(422, "invalid_input", message, field)


async def handle_http_error(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, HTTPException)  # noqa: S101  # narrows the type for mypy
    code = HTTP_ERROR_CODES.get(error.status_code, "http_error")
    return error_response(error.status_code, code, str(error.detail))


async def handle_database_down(_: Request, error: Exception) -> JSONResponse:
    """Money is never served stale or guessed: without PostgreSQL we say so (CP)."""
    logger.error("postgresql unavailable", extra={"error_type": type(error).__name__})
    return error_response(
        503,
        "service_unavailable",
        "Your money data cannot be reached right now. Nothing was changed. Try again shortly.",
        headers={"Retry-After": "5"},
    )


async def handle_unexpected_error(_: Request, error: Exception) -> JSONResponse:
    logger.error("unhandled error", exc_info=error)
    return error_response(500, "internal_error", "Something went wrong on our side. Try again.")


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(errors.AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(HTTPException, handle_http_error)
    for database_error in (OperationalError, InterfaceError, PoolTimeoutError, OSError):
        app.add_exception_handler(database_error, handle_database_down)
    app.add_exception_handler(Exception, handle_unexpected_error)
