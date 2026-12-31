"""The dashboard, the robot's board, and the days table."""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, status
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert

from app.cache import SCREEN_TTL_SECONDS
from app.dependencies import CacheDep, CurrentUser, ResourcesDep, SessionDep, TodayDep
from app.errors import InvalidInputError
from app.models import NoSpendDay
from app.schemas import DashboardResponse, SuggestionResponse, SuggestionUpdate
from app.services import suggestion_service
from app.services.dashboard_service import build_dashboard
from app.services.finance_service import load_finances

router = APIRouter(tags=["Dashboard"])


@router.get("/dashboard")
async def read_dashboard(
    user: CurrentUser, session: SessionDep, resources: ResourcesDep, today: TodayDep
) -> DashboardResponse:
    cache = resources.cache
    cache_key = await cache.screen_key("dashboard", user.id, today.isoformat())
    if cache_key is not None:
        cached = await cache.get_json(cache_key)
        if cached is not None:
            return DashboardResponse.model_validate(cached)

    finances = await load_finances(session, user, today)
    if await suggestion_service.refresh_board(session, resources.ai_queue, finances):
        await session.refresh(user)
        finances = await load_finances(session, user, today)
    dashboard = await build_dashboard(session, finances)
    if cache_key is not None:
        await cache.set_json(cache_key, dashboard.model_dump(mode="json"), SCREEN_TTL_SECONDS)
    return dashboard


@router.patch("/suggestions/{suggestion_id}")
async def answer_suggestion(
    suggestion_id: UUID,
    request: SuggestionUpdate,
    user: CurrentUser,
    session: SessionDep,
    cache: CacheDep,
    today: TodayDep,
) -> SuggestionResponse:
    """Accept an idea, turn it down, or say it is done."""
    finances = await load_finances(session, user, today)
    answered = await suggestion_service.answer(
        session, user, suggestion_id, request.status, finances
    )
    await cache.mark_changed(user.id)
    return answered


@router.post(
    "/suggestion-views",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="The robot has shown its new ideas",
)
async def mark_suggestions_seen(user: CurrentUser, session: SessionDep, cache: CacheDep) -> None:
    await suggestion_service.mark_seen(session, user.id)
    await cache.mark_changed(user.id)


@router.put("/no-spend-days/{day}", status_code=status.HTTP_204_NO_CONTENT)
async def mark_no_spend_day(
    day: date, user: CurrentUser, session: SessionDep, cache: CacheDep, today: TodayDep
) -> None:
    """Say that nothing was spent on a day, so no average is used for it."""
    if day > today:
        raise InvalidInputError("That day has not happened yet.", "day")
    await session.execute(
        insert(NoSpendDay).values(user_id=user.id, day=day).on_conflict_do_nothing()
    )
    await session.commit()
    await cache.mark_changed(user.id)


@router.delete("/no-spend-days/{day}", status_code=status.HTTP_204_NO_CONTENT)
async def unmark_no_spend_day(
    day: date, user: CurrentUser, session: SessionDep, cache: CacheDep
) -> None:
    await session.execute(
        delete(NoSpendDay).where(NoSpendDay.user_id == user.id, NoSpendDay.day == day)
    )
    await session.commit()
    await cache.mark_changed(user.id)
