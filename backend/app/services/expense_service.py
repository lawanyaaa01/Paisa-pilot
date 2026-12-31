"""Saving, finding and changing expenses."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import UnaryExpression, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import InvalidInputError
from app.models import Category, Event, Expense, Receipt
from app.schemas import ExpenseCreate, ExpenseSort, ExpenseUpdate
from app.services.records import apply_changes, get_owned

ORDER_BY: dict[ExpenseSort, tuple[UnaryExpression[Any], ...]] = {
    ExpenseSort.NEWEST: (Expense.spent_on.desc(), Expense.created_at.desc()),
    ExpenseSort.OLDEST: (Expense.spent_on.asc(), Expense.created_at.asc()),
    ExpenseSort.LARGEST: (Expense.amount_paise.desc(), Expense.created_at.desc()),
    ExpenseSort.SMALLEST: (Expense.amount_paise.asc(), Expense.created_at.desc()),
}


@dataclass(frozen=True, slots=True)
class ExpenseFilter:
    category: Category | None = None
    from_date: date | None = None
    to_date: date | None = None


async def list_expenses(
    session: AsyncSession,
    user_id: UUID,
    filters: ExpenseFilter,
    sort: ExpenseSort,
    limit: int,
    offset: int,
) -> tuple[Sequence[Expense], int]:
    conditions = [Expense.user_id == user_id]
    if filters.category is not None:
        conditions.append(Expense.category == filters.category)
    if filters.from_date is not None:
        conditions.append(Expense.spent_on >= filters.from_date)
    if filters.to_date is not None:
        conditions.append(Expense.spent_on <= filters.to_date)

    total = await session.scalar(select(func.count()).select_from(Expense).where(*conditions))
    expenses = await session.scalars(
        select(Expense)
        .where(*conditions)
        .order_by(*ORDER_BY[sort], Expense.id)
        .limit(limit)
        .offset(offset)
    )
    return expenses.all(), total or 0


async def daily_totals(
    session: AsyncSession, user_id: UUID, from_date: date, to_date: date
) -> list[tuple[date, int]]:
    rows = await session.execute(
        select(Expense.spent_on, func.sum(Expense.amount_paise))
        .where(Expense.user_id == user_id, Expense.spent_on.between(from_date, to_date))
        .group_by(Expense.spent_on)
        .order_by(Expense.spent_on)
    )
    return [(day, int(total)) for day, total in rows]


async def create_expenses(
    session: AsyncSession, user_id: UUID, requests: Sequence[ExpenseCreate], today: date
) -> list[Expense]:
    """Save all of them or none. A repeated client_reference returns the saved expense."""
    for request in requests:
        _reject_future_date(request.spent_on, today)
        await _check_links(session, user_id, request.event_id, request.receipt_id)

    saved_ids = [await _insert_once(session, user_id, request) for request in requests]
    expenses = await session.scalars(select(Expense).where(Expense.id.in_(saved_ids)))
    by_id = {expense.id: expense for expense in expenses}
    await session.commit()
    return [by_id[expense_id] for expense_id in dict.fromkeys(saved_ids)]


async def update_expense(
    session: AsyncSession, user_id: UUID, expense_id: UUID, changes: ExpenseUpdate, today: date
) -> Expense:
    expense = await get_owned(session, Expense, expense_id, user_id)
    if changes.spent_on is not None:
        _reject_future_date(changes.spent_on, today)
    await _check_links(session, user_id, changes.event_id, None)
    apply_changes(expense, changes)
    await session.commit()
    return expense


async def delete_expense(session: AsyncSession, user_id: UUID, expense_id: UUID) -> None:
    expense = await get_owned(session, Expense, expense_id, user_id)
    await session.delete(expense)
    await session.commit()


def _reject_future_date(spent_on: date, today: date) -> None:
    if spent_on > today:
        raise InvalidInputError("An expense cannot be dated in the future.", "spent_on")


async def _check_links(
    session: AsyncSession, user_id: UUID, event_id: UUID | None, receipt_id: UUID | None
) -> None:
    if event_id is not None:
        await get_owned(session, Event, event_id, user_id)
    if receipt_id is not None:
        await get_owned(session, Receipt, receipt_id, user_id)


async def _insert_once(session: AsyncSession, user_id: UUID, request: ExpenseCreate) -> UUID:
    values = request.model_dump(exclude={"suggested_category"})
    inserted_id: UUID | None = await session.scalar(
        insert(Expense)
        .values(user_id=user_id, **values)
        .on_conflict_do_nothing(index_elements=["user_id", "client_reference"])
        .returning(Expense.id)
    )
    if inserted_id is not None:
        return inserted_id
    existing_id = await session.scalar(
        select(Expense.id).where(
            Expense.user_id == user_id, Expense.client_reference == request.client_reference
        )
    )
    if existing_id is None:
        raise InvalidInputError("This expense could not be saved.", "client_reference")
    return existing_id
