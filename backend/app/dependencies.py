"""Everything a route can ask for with Depends."""

from collections.abc import Awaitable, Callable
from datetime import date
from typing import Annotated

from fastapi import Depends, Request, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app import security
from app.cache import Cache
from app.clock import current_date
from app.config import Settings, get_settings
from app.db import get_db
from app.errors import AuthenticationError, PayloadTooLargeError
from app.models import User
from app.resources import Resources

bearer_scheme = HTTPBearer(auto_error=False, description="Access token from /auth/login")


def get_resources(request: Request) -> Resources:
    resources: Resources = request.app.state.resources
    return resources


def get_cache(resources: Annotated[Resources, Depends(get_resources)]) -> Cache:
    return resources.cache


SettingsDep = Annotated[Settings, Depends(get_settings)]
SessionDep = Annotated[AsyncSession, Depends(get_db)]
ResourcesDep = Annotated[Resources, Depends(get_resources)]
CacheDep = Annotated[Cache, Depends(get_cache)]
TodayDep = Annotated[date, Depends(current_date)]


async def get_current_user(
    session: SessionDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> User:
    user_id = security.read_access_token(credentials.credentials, settings) if credentials else None
    user = await session.get(User, user_id) if user_id else None
    if user is None:
        raise AuthenticationError("Log in to continue.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def limit_per_user(name: str, limit: int, window_seconds: int) -> Callable[..., Awaitable[None]]:
    async def check(user: CurrentUser, resources: ResourcesDep) -> None:
        await resources.rate_limiter.check(name, str(user.id), limit, window_seconds)

    return check


def limit_per_address(name: str, limit: int, window_seconds: int) -> Callable[..., Awaitable[None]]:
    async def check(request: Request, resources: ResourcesDep) -> None:
        address = request.client.host if request.client else "unknown"
        await resources.rate_limiter.check(name, address, limit, window_seconds)

    return check


async def read_upload(file: UploadFile, max_bytes: int) -> bytes:
    """Stop reading one byte past the limit instead of loading a huge file."""
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise PayloadTooLargeError(f"Keep the file under {max_bytes // (1024 * 1024)} MB.", "file")
    return data
