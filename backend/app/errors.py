"""Errors raised by services. They know nothing about HTTP; main.py maps them to codes."""


class AppError(Exception):
    code = "app_error"

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.field = field


class NotFoundError(AppError):
    code = "not_found"


class ConflictError(AppError):
    code = "conflict"


class InvalidInputError(AppError):
    code = "invalid_input"


class AuthenticationError(AppError):
    code = "not_authenticated"


class RateLimitedError(AppError):
    code = "rate_limited"

    def __init__(self, message: str, retry_after_seconds: int) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class PayloadTooLargeError(AppError):
    code = "file_too_large"


class UnsupportedFileError(AppError):
    code = "unsupported_file"


class ServiceUnavailableError(AppError):
    code = "service_unavailable"
