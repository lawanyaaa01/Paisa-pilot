"""This month's budget, health score and streak, in one response."""

from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import exists, select, union
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Autopay, Expense, Goal, NoSpendDay, RecoveryPlan, User
from app.schemas import (
    Badge,
    BudgetStatusResponse,
    HealthScoreResponse,
    SummaryResponse,
    UpcomingAutopayResponse,
)
from app.services.budget_engine import AutopayItem, calculate
from app.services.budget_health import FULL_HABIT_STREAK, current_streak, health_score
from app.services.finance_service import load_snapshot
from app.services.pay_cycle import next_payment_date

STREAK_LOOKBACK_DAYS = 400


async def build_summary(session: AsyncSession, user: User, today: date) -> SummaryResponse:
    snapshot = await load_snapshot(session, user, today)
    status = calculate(snapshot)
    streak = await load_streak(session, user.id, today)
    return SummaryResponse(
        today=today,
        status=BudgetStatusResponse.model_validate(status),
        health=HealthScoreResponse.model_validate(health_score(status, streak)),
        streak_days=streak,
        badges=await _earned_badges(session, user.id, streak, today),
        next_autopay=_next_autopay(snapshot.autopays, today),
        is_survival_mode=snapshot.is_survival_mode,
    )


async def load_streak(session: AsyncSession, user_id: UUID, today: date) -> int:
    """Saying that nothing was spent counts as filling in the day."""
    since = today - timedelta(days=STREAK_LOOKBACK_DAYS)
    filled_days = await session.scalars(
        union(
            select(Expense.spent_on).where(Expense.user_id == user_id, Expense.spent_on >= since),
            select(NoSpendDay.day).where(NoSpendDay.user_id == user_id, NoSpendDay.day >= since),
        )
    )
    return current_streak(set(filled_days), today)


async def _earned_badges(
    session: AsyncSession, user_id: UUID, streak: int, today: date
) -> list[Badge]:
    has_reached_goal, has_finished_recovery, has_cancelled_autopay = (
        await session.execute(
            select(
                exists().where(Goal.user_id == user_id, Goal.saved_paise >= Goal.target_paise),
                exists().where(
                    RecoveryPlan.user_id == user_id,
                    RecoveryPlan.cycle_start < today - timedelta(days=31),
                ),
                exists().where(Autopay.user_id == user_id, Autopay.cancelled_on.is_not(None)),
            )
        )
    ).one()
    earned = {
        Badge.FIRST_GOAL: has_reached_goal,
        Badge.COMEBACK_KID: has_finished_recovery,
        Badge.SUBSCRIPTION_SLAYER: has_cancelled_autopay,
        Badge.WEEK_STREAK: streak >= FULL_HABIT_STREAK,
    }
    return [badge for badge, is_earned in earned.items() if is_earned]


def _next_autopay(autopays: tuple[AutopayItem, ...], today: date) -> UpcomingAutopayResponse | None:
    upcoming = [
        UpcomingAutopayResponse(
            id=autopay.id,
            name=autopay.name,
            amount_paise=autopay.amount_paise,
            due_on=next_payment_date(autopay.first_due_on, autopay.frequency, today),
        )
        for autopay in autopays
        if autopay.cancelled_on is None
    ]
    return min(upcoming, key=lambda autopay: autopay.due_on, default=None)
