"""Profile changes, survival mode and account deletion."""

from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.schemas import UserUpdate
from app.services.pay_cycle import cycle_containing
from app.services.records import apply_changes


async def update_user(session: AsyncSession, user: User, changes: UserUpdate, today: date) -> User:
    apply_changes(user, changes, exclude={"is_survival_mode"})

    if changes.is_survival_mode is not None:
        cycle_end = cycle_containing(today, user.payday).end
        user.survival_mode_until = cycle_end if changes.is_survival_mode else None

    await session.commit()
    return user


async def delete_user(session: AsyncSession, user: User) -> None:
    """Foreign keys cascade, so every row the user owns goes with the account."""
    await session.delete(user)
    await session.commit()
