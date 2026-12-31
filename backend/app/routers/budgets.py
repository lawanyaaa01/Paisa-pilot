"""Monthly limits, one per category."""

from fastapi import APIRouter, status

from app.dependencies import CacheDep, CurrentUser, SessionDep
from app.models import Category
from app.schemas import BudgetResponse, BudgetWrite
from app.services import plan_service

router = APIRouter(prefix="/budgets", tags=["Budgets"])


@router.get("")
async def list_budgets(user: CurrentUser, session: SessionDep) -> list[BudgetResponse]:
    budgets = await plan_service.list_budgets(session, user.id)
    return [BudgetResponse.model_validate(budget) for budget in budgets]


@router.put("/{category}")
async def set_budget(
    category: Category,
    request: BudgetWrite,
    user: CurrentUser,
    session: SessionDep,
    cache: CacheDep,
) -> BudgetResponse:
    budget = await plan_service.set_budget(session, user.id, category, request.limit_paise)
    await cache.mark_changed(user.id)
    return BudgetResponse.model_validate(budget)


@router.delete("/{category}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_budget(
    category: Category, user: CurrentUser, session: SessionDep, cache: CacheDep
) -> None:
    await plan_service.delete_budget(session, user.id, category)
    await cache.mark_changed(user.id)
