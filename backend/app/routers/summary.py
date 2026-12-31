"""This month's budget, and "what if I bought this?"."""

from fastapi import APIRouter

from app.cache import SCREEN_TTL_SECONDS
from app.dependencies import CacheDep, CurrentUser, SessionDep, TodayDep
from app.schemas import (
    GoalDelayResponse,
    SimulationCreate,
    SimulationResponse,
    SummaryResponse,
)
from app.services.budget_health import simulate_purchase
from app.services.finance_service import load_finances
from app.services.goal_planner import goal_delays
from app.services.summary_service import build_summary

router = APIRouter(tags=["Budget status"])


@router.get("/summary")
async def read_summary(
    user: CurrentUser, session: SessionDep, cache: CacheDep, today: TodayDep
) -> SummaryResponse:
    cache_key = await cache.screen_key("summary", user.id, today.isoformat())
    if cache_key is not None:
        cached = await cache.get_json(cache_key)
        if cached is not None:
            return SummaryResponse.model_validate(cached)

    summary = await build_summary(session, user, today)
    if cache_key is not None:
        await cache.set_json(cache_key, summary.model_dump(mode="json"), SCREEN_TTL_SECONDS)
    return summary


@router.post("/simulations", summary="What happens if I buy this today?")
async def simulate(
    request: SimulationCreate, user: CurrentUser, session: SessionDep, today: TodayDep
) -> SimulationResponse:
    """Calculates only. Nothing is saved."""
    finances = await load_finances(session, user, today)
    result = simulate_purchase(finances.snapshot(), request.amount_paise, request.category)
    return SimulationResponse(
        verdict=result.verdict,
        safe_today_before_paise=result.before.safe_today_paise,
        safe_today_after_paise=result.after.safe_today_paise,
        daily_allowance_after_paise=result.next_days_allowance_paise,
        left_after_paise=result.after.left_paise,
        shortfall_paise=result.shortfall_paise,
        goal_delays=[
            GoalDelayResponse(name=delay.name, before=delay.before, after=delay.after)
            for delay in goal_delays(finances.plan_input, request.amount_paise)
        ],
    )
