"""Liveness for the load balancer, and readiness details for people."""

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.dependencies import ResourcesDep, SessionDep

router = APIRouter(prefix="/health", tags=["Health"])


class LivenessResponse(BaseModel):
    status: str = "ok"


class ReadinessResponse(BaseModel):
    postgresql: bool
    mongodb: bool
    redis: bool
    gemini_configured: bool
    storage_configured: bool


@router.get("", summary="Is the process running?")
async def check_liveness() -> LivenessResponse:
    return LivenessResponse()


@router.get("/ready", summary="Which dependencies can be reached?")
async def check_readiness(
    session: SessionDep, resources: ResourcesDep, response: Response
) -> ReadinessResponse:
    """Only PostgreSQL is required. The app degrades gracefully without the others."""
    try:
        await session.execute(text("SELECT 1"))
        is_postgresql_up = True
    except (SQLAlchemyError, OSError):
        is_postgresql_up = False
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        postgresql=is_postgresql_up,
        mongodb=await resources.documents.ping(),
        redis=await resources.redis.ping(),
        gemini_configured=resources.gemini.is_configured,
        storage_configured=resources.storage.is_configured,
    )
