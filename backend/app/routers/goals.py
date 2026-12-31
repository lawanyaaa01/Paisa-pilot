"""Savings goals: check one, save it, and pick a way forward when it does not fit."""

from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.dependencies import (
    CacheDep,
    CurrentUser,
    ResourcesDep,
    SessionDep,
    TodayDep,
    limit_per_user,
)
from app.models import AiTaskKind, Goal
from app.schemas import (
    AiTaskResponse,
    ContributionCreate,
    GoalCheck,
    GoalCreate,
    GoalPlanResponse,
    GoalPreviewResponse,
    GoalResponse,
    GoalUpdate,
    PlanChoiceCreate,
)
from app.services import goal_service
from app.services.ai_task_service import describe_task
from app.services.finance_service import load_finances
from app.services.records import get_owned

router = APIRouter(tags=["Goals"])

ONE_HOUR = 60 * 60


@router.get("/goals")
async def list_goals(user: CurrentUser, session: SessionDep, today: TodayDep) -> list[GoalResponse]:
    return await goal_service.list_goals(session, await load_finances(session, user, today))


@router.post("/goal-previews", summary="Could I reach this goal in time?")
async def check_goal(
    request: GoalCheck, user: CurrentUser, session: SessionDep, today: TodayDep
) -> GoalPreviewResponse:
    """Calculates only. Nothing is saved."""
    return await goal_service.check_goal(session, user, request, today)


@router.post("/goals", status_code=status.HTTP_201_CREATED)
async def create_goal(
    request: GoalCreate, user: CurrentUser, session: SessionDep, cache: CacheDep, today: TodayDep
) -> GoalResponse:
    goal = await goal_service.create_goal(session, user, request, today)
    await cache.mark_changed(user.id)
    return await goal_service.read_goal(session, user, goal.id, today)


@router.patch("/goals/{goal_id}")
async def update_goal(
    goal_id: UUID,
    changes: GoalUpdate,
    user: CurrentUser,
    session: SessionDep,
    cache: CacheDep,
    today: TodayDep,
) -> GoalResponse:
    await goal_service.update_goal(session, user.id, goal_id, changes, today)
    await cache.mark_changed(user.id)
    return await goal_service.read_goal(session, user, goal_id, today)


@router.delete("/goals/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_goal(
    goal_id: UUID, user: CurrentUser, session: SessionDep, cache: CacheDep
) -> None:
    await goal_service.delete_goal(session, user.id, goal_id)
    await cache.mark_changed(user.id)


@router.post("/goals/{goal_id}/contributions", status_code=status.HTTP_201_CREATED)
async def add_contribution(
    goal_id: UUID,
    request: ContributionCreate,
    user: CurrentUser,
    session: SessionDep,
    cache: CacheDep,
    today: TodayDep,
) -> GoalResponse:
    await goal_service.add_contribution(session, user.id, goal_id, request.amount_paise, today)
    await cache.mark_changed(user.id)
    return await goal_service.read_goal(session, user, goal_id, today)


@router.get("/goals/{goal_id}/plan")
async def read_goal_plan(
    goal_id: UUID, user: CurrentUser, session: SessionDep, today: TodayDep
) -> GoalPlanResponse:
    """The verdict, the sum behind it, and up to three ways forward with their consequences."""
    return await goal_service.read_plan(session, user, goal_id, today)


@router.post("/goals/{goal_id}/plan-choices", status_code=status.HTTP_201_CREATED)
async def choose_way_forward(
    goal_id: UUID,
    request: PlanChoiceCreate,
    user: CurrentUser,
    session: SessionDep,
    cache: CacheDep,
    today: TodayDep,
) -> GoalPlanResponse:
    """Apply one choice and calculate everything again."""
    await goal_service.apply_choice(session, user, goal_id, request.choice, today)
    await cache.mark_changed(user.id)
    return await goal_service.read_plan(session, user, goal_id, today)


@router.post(
    "/goals/{goal_id}/explanations",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(limit_per_user("explanations", 20, ONE_HOUR))],
)
async def request_explanation(
    goal_id: UUID,
    user: CurrentUser,
    session: SessionDep,
    resources: ResourcesDep,
    today: TodayDep,
) -> AiTaskResponse:
    """Ask Gemini to retell the choices for this person. The task disappears once it is done."""
    await get_owned(session, Goal, goal_id, user.id)
    task = await resources.ai_queue.add_once(
        session,
        user.id,
        AiTaskKind.GOAL_EXPLANATION,
        {"goal_id": str(goal_id), "today": today.isoformat()},
    )
    return describe_task(task)
