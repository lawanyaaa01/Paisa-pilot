"""Shared lookups that always filter by owner, so one user can never reach another's data."""

from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import NotFoundError
from app.models import OwnedMixin


async def get_owned[Record: OwnedMixin](
    session: AsyncSession, model: type[Record], record_id: UUID, user_id: UUID
) -> Record:
    record = await session.scalar(
        select(model).where(model.id == record_id, model.user_id == user_id)
    )
    if record is None:
        raise NotFoundError(f"This {model.__name__.lower()} no longer exists.")
    return record


def apply_changes(record: object, changes: BaseModel, exclude: set[str] | None = None) -> None:
    """Copy only the fields the client actually sent."""
    for name, value in changes.model_dump(exclude_unset=True, exclude=exclude).items():
        setattr(record, name, value)
