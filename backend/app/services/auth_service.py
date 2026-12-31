"""Registration, login and refresh token rotation."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import security
from app.config import Settings
from app.errors import AuthenticationError, ConflictError
from app.models import RefreshToken, User
from app.schemas import RegisterRequest

# Two tabs can refresh at the same moment. Only later reuse is treated as theft.
REUSE_GRACE = timedelta(seconds=10)
SESSION_ENDED = "Your session has ended. Log in again."


@dataclass(frozen=True, slots=True)
class IssuedTokens:
    access_token: str
    refresh_token: str


async def register(
    session: AsyncSession, settings: Settings, request: RegisterRequest, today: date
) -> IssuedTokens:
    user = User(
        email=request.email,
        password_hash=await security.hash_password(request.password),
        display_name=request.display_name,
        language=request.language,
        tracking_started_on=today,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as error:
        await session.rollback()
        raise ConflictError("An account with this email already exists.", "email") from error
    tokens = _issue_tokens(session, settings, user.id, uuid4())
    await session.commit()
    return tokens


async def log_in(
    session: AsyncSession, settings: Settings, email: str, password: str
) -> IssuedTokens:
    user = await session.scalar(select(User).where(User.email == email))
    is_valid = await security.verify_password(password, user.password_hash if user else None)
    if user is None or not is_valid:
        raise AuthenticationError("Email or password is incorrect.")
    tokens = _issue_tokens(session, settings, user.id, uuid4())
    await session.commit()
    return tokens


async def refresh(session: AsyncSession, settings: Settings, refresh_token: str) -> IssuedTokens:
    now = datetime.now(UTC)
    stored = await session.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == security.hash_refresh_token(refresh_token))
        .with_for_update()
    )
    if stored is None or stored.expires_at <= now:
        raise AuthenticationError(SESSION_ENDED)
    if stored.revoked_at is not None and now - stored.revoked_at > REUSE_GRACE:
        await _revoke_family(session, stored.family_id, now)
        await session.commit()
        raise AuthenticationError(SESSION_ENDED)

    stored.revoked_at = stored.revoked_at or now
    tokens = _issue_tokens(session, settings, stored.user_id, stored.family_id)
    await session.commit()
    return tokens


async def log_out(session: AsyncSession, refresh_token: str) -> None:
    stored = await session.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == security.hash_refresh_token(refresh_token)
        )
    )
    if stored is not None:
        # Backdated past the grace period, so a logged-out token stops working at once.
        await _revoke_family(session, stored.family_id, datetime.now(UTC) - 2 * REUSE_GRACE)
        await session.commit()


def _issue_tokens(
    session: AsyncSession, settings: Settings, user_id: UUID, family_id: UUID
) -> IssuedTokens:
    refresh_token = security.create_refresh_token()
    session.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id,
            token_hash=security.hash_refresh_token(refresh_token),
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_days),
        )
    )
    return IssuedTokens(security.create_access_token(user_id, settings), refresh_token)


async def _revoke_family(session: AsyncSession, family_id: UUID, revoked_at: datetime) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id)
        .values(revoked_at=revoked_at)
    )
