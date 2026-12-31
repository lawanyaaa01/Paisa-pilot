"""Request ids, access logs, a request size cap and security headers."""

import logging
import time
from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import FastAPI, Request, Response

from app.config import Settings
from app.error_handlers import error_response
from app.logging_setup import request_id

logger = logging.getLogger(__name__)

MAX_REQUEST_BYTES = 5 * 1024 * 1024
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
ONE_YEAR_SECONDS = 31_536_000


def register_middleware(app: FastAPI, settings: Settings) -> None:
    @app.middleware("http")
    async def track_request(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        current_id = uuid4().hex
        request_id.set(current_id)
        started_at = time.perf_counter()

        content_length = request.headers.get("content-length", "0")
        if content_length.isdigit() and int(content_length) > MAX_REQUEST_BYTES:
            response: Response = error_response(
                413, "file_too_large", "This request is larger than the server accepts."
            )
        else:
            response = await call_next(request)

        response.headers.update(SECURITY_HEADERS)
        response.headers["X-Request-ID"] = current_id
        if settings.is_production:
            response.headers["Strict-Transport-Security"] = f"max-age={ONE_YEAR_SECONDS}"
        logger.info(
            "request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - started_at) * 1000),
            },
        )
        return response
