"""Category limits, autopays and events: the things a month is planned around."""

from collections.abc import Sequence
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import ConflictError, InvalidInputError
from app.models import Autopay, Budget, Category, Event
from app.schemas import (
    AutopayCreate,
    AutopayFlag,
    AutopayResponse,
    AutopayUpdate,
    EventCreate,
    EventUpdate,
)
from app.services.pay_cycle import monthly_cost, next_payment_date
from app.services.records import apply_changes, get_owned

UNUSED_AFTER = timedelta(days=45)


async def list_budgets(session: AsyncSession, user_id: UUID) -> Sequence[Budget]:
    budgets = await session.scalars(
        select(Budget).where(Budget.user_id == user_id).order_by(Budget.category)
    )
    return budgets.all()


async def set_budget(
    session: AsyncSession, user_id: UUID, category: Category, limit_paise: int
) -> Budget:
    budget: Budget | None = await session.scalar(
        insert(Budget)
        .values(user_id=user_id, category=category, limit_paise=limit_paise)
        .on_conflict_do_update(
            index_elements=["user_id", "category"], set_={"limit_paise": limit_paise}
        )
        .returning(Budget),
        execution_options={"populate_existing": True},
    )
    await session.commit()
    if budget is None:
        raise ConflictError("This limit could not be saved.")
    return budget


async def delete_budget(session: AsyncSession, user_id: UUID, category: Category) -> None:
    await session.execute(
        delete(Budget).where(Budget.user_id == user_id, Budget.category == category)
    )
    await session.commit()


async def list_autopays(session: AsyncSession, user_id: UUID) -> Sequence[Autopay]:
    autopays = await session.scalars(
        select(Autopay).where(Autopay.user_id == user_id).order_by(Autopay.created_at)
    )
    return autopays.all()


async def create_autopay(session: AsyncSession, user_id: UUID, request: AutopayCreate) -> Autopay:
    autopay = Autopay(user_id=user_id, **request.model_dump())
    session.add(autopay)
    await session.commit()
    return autopay


async def update_autopay(
    session: AsyncSession, user_id: UUID, autopay_id: UUID, changes: AutopayUpdate, today: date
) -> Autopay:
    autopay = await get_owned(session, Autopay, autopay_id, user_id)
    if changes.amount_paise is not None and changes.amount_paise != autopay.amount_paise:
        autopay.previous_amount_paise = autopay.amount_paise
    if changes.is_cancelled is not None:
        autopay.cancelled_on = today if changes.is_cancelled else None
    apply_changes(autopay, changes, exclude={"is_cancelled"})
    await session.commit()
    return autopay


async def delete_autopay(session: AsyncSession, user_id: UUID, autopay_id: UUID) -> None:
    await session.delete(await get_owned(session, Autopay, autopay_id, user_id))
    await session.commit()


def autopay_flags(autopay: Autopay, today: date) -> list[AutopayFlag]:
    if autopay.cancelled_on is not None:
        return []
    flags = []
    if autopay.previous_amount_paise and autopay.previous_amount_paise < autopay.amount_paise:
        flags.append(AutopayFlag.PRICE_INCREASED)
    if autopay.last_used_on is not None and today - autopay.last_used_on > UNUSED_AFTER:
        flags.append(AutopayFlag.POSSIBLY_UNUSED)
    return flags


def describe_autopay(autopay: Autopay, today: date) -> AutopayResponse:
    is_active = autopay.cancelled_on is None
    return AutopayResponse(
        id=autopay.id,
        name=autopay.name,
        amount_paise=autopay.amount_paise,
        previous_amount_paise=autopay.previous_amount_paise,
        category=autopay.category,
        frequency=autopay.frequency,
        first_due_on=autopay.first_due_on,
        next_due_on=(
            next_payment_date(autopay.first_due_on, autopay.frequency, today) if is_active else None
        ),
        last_used_on=autopay.last_used_on,
        cancelled_on=autopay.cancelled_on,
        monthly_cost_paise=monthly_cost(autopay.amount_paise, autopay.frequency),
        flags=autopay_flags(autopay, today),
    )


async def list_events(session: AsyncSession, user_id: UUID) -> Sequence[Event]:
    events = await session.scalars(
        select(Event).where(Event.user_id == user_id).order_by(Event.event_date)
    )
    return events.all()


async def create_event(
    session: AsyncSession, user_id: UUID, request: EventCreate, today: date
) -> Event:
    _reject_past_date(request.event_date, today)
    event = Event(user_id=user_id, saving_started_on=today, **request.model_dump())
    session.add(event)
    await session.commit()
    return event


async def update_event(
    session: AsyncSession, user_id: UUID, event_id: UUID, changes: EventUpdate, today: date
) -> Event:
    event = await get_owned(session, Event, event_id, user_id)
    if changes.event_date is not None:
        _reject_past_date(changes.event_date, today)
    apply_changes(event, changes)
    await session.commit()
    return event


async def delete_event(session: AsyncSession, user_id: UUID, event_id: UUID) -> None:
    await session.delete(await get_owned(session, Event, event_id, user_id))
    await session.commit()


def _reject_past_date(event_date: date, today: date) -> None:
    if event_date < today:
        raise InvalidInputError("Pick today or a later date.", "event_date")
