"""Ways out of an overspend: preview them, apply one, undo it."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.dependencies import CacheDep, CurrentUser, SessionDep, TodayDep
from app.models import Category
from app.schemas import RecoveryOptionsResponse, RecoveryPlanCreate, RecoveryPlanResponse
from app.services import recovery_service

router = APIRouter(tags=["Recovery"])


@router.get("/recovery-options")
async def list_recovery_options(
    user: CurrentUser,
    session: SessionDep,
    today: TodayDep,
    category: Annotated[
        Category | None, Query(description="Leave out when the whole month is overdrawn.")
    ] = None,
) -> RecoveryOptionsResponse:
    return await recovery_service.preview_options(session, user, category, today)


@router.get("/recovery-plans")
async def list_recovery_plans(
    user: CurrentUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[RecoveryPlanResponse]:
    return await recovery_service.list_plans(session, user.id, limit)


@router.post("/recovery-plans", status_code=status.HTTP_201_CREATED)
async def apply_recovery_plan(
    request: RecoveryPlanCreate,
    user: CurrentUser,
    session: SessionDep,
    cache: CacheDep,
    today: TodayDep,
) -> RecoveryPlanResponse:
    plan = await recovery_service.apply_plan(
        session, user, request.strategy, request.category, today
    )
    await cache.mark_changed(user.id)
    return plan


@router.delete("/recovery-plans/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
async def undo_recovery_plan(
    plan_id: UUID, user: CurrentUser, session: SessionDep, cache: CacheDep
) -> None:
    await recovery_service.undo_plan(session, user.id, plan_id)
    await cache.mark_changed(user.id)
