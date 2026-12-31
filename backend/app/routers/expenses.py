"""Expenses: list, add one or many, change and delete."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.dependencies import (
    CacheDep,
    CurrentUser,
    ResourcesDep,
    SessionDep,
    TodayDep,
)
from app.errors import InvalidInputError
from app.models import Category
from app.schemas import (
    DailyTotalResponse,
    ExpenseBatchCreate,
    ExpenseBatchResponse,
    ExpenseCreate,
    ExpenseResponse,
    ExpenseSort,
    ExpenseUpdate,
    Page,
)
from app.services import expense_service
from app.services.document_store import DocumentStore
from app.services.expense_service import ExpenseFilter

router = APIRouter(tags=["Expenses"])

MAX_CALENDAR_DAYS = 366


@router.get("/expenses")
async def list_expenses(
    user: CurrentUser,
    session: SessionDep,
    category: Category | None = None,
    from_date: Annotated[date | None, Query(alias="from")] = None,
    to_date: Annotated[date | None, Query(alias="to")] = None,
    sort: ExpenseSort = ExpenseSort.NEWEST,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[ExpenseResponse]:
    filters = ExpenseFilter(category, from_date, to_date)
    expenses, total = await expense_service.list_expenses(
        session, user.id, filters, sort, limit, offset
    )
    return Page(
        items=[ExpenseResponse.model_validate(expense) for expense in expenses],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/daily-totals", summary="Amount spent on each day, for the calendar")
async def list_daily_totals(
    user: CurrentUser,
    session: SessionDep,
    from_date: Annotated[date, Query(alias="from")],
    to_date: Annotated[date, Query(alias="to")],
) -> list[DailyTotalResponse]:
    if (to_date - from_date).days > MAX_CALENDAR_DAYS:
        raise InvalidInputError(f"Ask for at most {MAX_CALENDAR_DAYS} days.", "to")
    totals = await expense_service.daily_totals(session, user.id, from_date, to_date)
    return [DailyTotalResponse(day=day, amount_paise=amount) for day, amount in totals]


@router.post("/expenses", status_code=status.HTTP_201_CREATED)
async def create_expense(
    request: ExpenseCreate,
    user: CurrentUser,
    session: SessionDep,
    resources: ResourcesDep,
    today: TodayDep,
) -> ExpenseResponse:
    [expense] = await expense_service.create_expenses(session, user.id, [request], today)
    await resources.cache.mark_changed(user.id)
    await _learn_corrections(resources.documents, user.id, [request])
    return ExpenseResponse.model_validate(expense)


@router.post("/expense-batches", status_code=status.HTTP_201_CREATED)
async def create_expense_batch(
    request: ExpenseBatchCreate,
    user: CurrentUser,
    session: SessionDep,
    resources: ResourcesDep,
    today: TodayDep,
) -> ExpenseBatchResponse:
    """Save everything from one voice note or receipt together, or nothing at all."""
    expenses = await expense_service.create_expenses(session, user.id, request.expenses, today)
    await resources.cache.mark_changed(user.id)
    await _learn_corrections(resources.documents, user.id, request.expenses)
    return ExpenseBatchResponse(
        expenses=[ExpenseResponse.model_validate(expense) for expense in expenses]
    )


@router.patch("/expenses/{expense_id}")
async def update_expense(
    expense_id: UUID,
    changes: ExpenseUpdate,
    user: CurrentUser,
    session: SessionDep,
    cache: CacheDep,
    today: TodayDep,
) -> ExpenseResponse:
    expense = await expense_service.update_expense(session, user.id, expense_id, changes, today)
    await cache.mark_changed(user.id)
    return ExpenseResponse.model_validate(expense)


@router.delete("/expenses/{expense_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_expense(
    expense_id: UUID, user: CurrentUser, session: SessionDep, cache: CacheDep
) -> None:
    await expense_service.delete_expense(session, user.id, expense_id)
    await cache.mark_changed(user.id)


async def _learn_corrections(
    documents: DocumentStore, user_id: UUID, requests: list[ExpenseCreate]
) -> None:
    """Remember when the person picked a different category than the assistant suggested."""
    for request in requests:
        phrase = request.merchant or request.note
        was_corrected = request.suggested_category not in (None, request.category)
        if phrase and was_corrected:
            await documents.learn_category(user_id, phrase, request.category)
