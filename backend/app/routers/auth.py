"""Log in and stay logged in.

The short-lived access token goes in the JSON body. The refresh token only ever travels in an
HttpOnly cookie, so page scripts cannot read it.
"""

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Response, status

from app.config import Settings
from app.dependencies import ResourcesDep, SessionDep, SettingsDep, TodayDep, limit_per_address
from app.errors import AuthenticationError
from app.schemas import LoginRequest, RegisterRequest, TokenResponse
from app.services import auth_service
from app.services.auth_service import IssuedTokens

router = APIRouter(prefix="/auth", tags=["Auth"])

REFRESH_COOKIE = "refresh_token"
COOKIE_PATH = "/api/v1/auth"
QUARTER_HOUR = 15 * 60
SECONDS_PER_DAY = 24 * 60 * 60

RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]


def _respond(response: Response, settings: Settings, tokens: IssuedTokens) -> TokenResponse:
    response.set_cookie(
        REFRESH_COOKIE,
        tokens.refresh_token,
        max_age=settings.refresh_token_days * SECONDS_PER_DAY,
        path=COOKIE_PATH,
        httponly=True,
        secure=settings.is_production,
        samesite="lax",
    )
    return TokenResponse(
        access_token=tokens.access_token,
        expires_in_seconds=settings.access_token_minutes * 60,
    )


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_per_address("register", 20, QUARTER_HOUR))],
)
async def register(
    request: RegisterRequest,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    today: TodayDep,
) -> TokenResponse:
    tokens = await auth_service.register(session, settings, request, today)
    return _respond(response, settings, tokens)


@router.post("/login", dependencies=[Depends(limit_per_address("login", 50, QUARTER_HOUR))])
async def log_in(
    request: LoginRequest,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    resources: ResourcesDep,
) -> TokenResponse:
    # Addresses can be faked, so guesses are also counted per account.
    await resources.rate_limiter.check("login-email", request.email, 10, QUARTER_HOUR)
    tokens = await auth_service.log_in(session, settings, request.email, request.password)
    return _respond(response, settings, tokens)


@router.post("/refresh")
async def refresh(
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    refresh_token: RefreshCookie = None,
) -> TokenResponse:
    if refresh_token is None:
        raise AuthenticationError("Log in to continue.")
    return _respond(
        response, settings, await auth_service.refresh(session, settings, refresh_token)
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def log_out(
    response: Response, session: SessionDep, refresh_token: RefreshCookie = None
) -> None:
    if refresh_token is not None:
        await auth_service.log_out(session, refresh_token)
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)
