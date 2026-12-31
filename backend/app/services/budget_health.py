"""Health score, streak, badges and "can I afford it", all worked out by rules."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from app.models import Category
from app.services.budget_engine import (
    BudgetStatus,
    GoalStatus,
    Snapshot,
    SpentItem,
    calculate,
)

BUDGET_POINTS = 40
PACE_POINTS = 25
HABIT_POINTS = 20
GOAL_POINTS = 15
FULL_HABIT_STREAK = 7


class Verdict(StrEnum):
    COMFORTABLE = "comfortable"
    TIGHT = "tight"
    NOT_AFFORDABLE = "not_affordable"


@dataclass(frozen=True, slots=True)
class HealthScore:
    budget_points: int
    pace_points: int
    habit_points: int
    goal_points: int

    @property
    def total(self) -> int:
        return self.budget_points + self.pace_points + self.habit_points + self.goal_points


@dataclass(frozen=True, slots=True)
class PurchaseSimulation:
    verdict: Verdict
    before: BudgetStatus
    after: BudgetStatus
    shortfall_paise: int

    @property
    def next_days_allowance_paise(self) -> int:
        """The daily limit from tomorrow on, once today's purchase has been paid."""
        days_after_today = self.after.days_left - 1
        if days_after_today == 0:
            return 0
        return max(0, self.after.left_paise) // days_after_today


def current_streak(logged_days: Collection[date], today: date) -> int:
    """Days in a row with an entry. Today not being logged yet does not break it."""
    day = today if today in logged_days else today - timedelta(days=1)
    streak = 0
    while day in logged_days:
        streak += 1
        day -= timedelta(days=1)
    return streak


def health_score(status: BudgetStatus, streak: int) -> HealthScore:
    limited = [item for item in status.categories if item.left_paise is not None]
    within = sum(1 for item in limited if item.left_paise is not None and item.left_paise >= 0)
    budget_points = BUDGET_POINTS * within // len(limited) if limited else BUDGET_POINTS // 2

    planned_left = next(
        (
            point.planned_left_paise
            for point in reversed(status.glide_path)
            if point.actual_left_paise is not None
        ),
        0,
    )
    if status.left_paise >= planned_left:
        pace_points = PACE_POINTS
    elif status.left_paise > 0:
        pace_points = PACE_POINTS * status.left_paise // planned_left
    else:
        pace_points = 0

    return HealthScore(
        budget_points=budget_points,
        pace_points=pace_points,
        habit_points=HABIT_POINTS * min(streak, FULL_HABIT_STREAK) // FULL_HABIT_STREAK,
        goal_points=_goal_points(status.goals),
    )


def _goal_points(goals: tuple[GoalStatus, ...]) -> int:
    if any(goal.contributed_this_cycle_paise > 0 for goal in goals):
        return GOAL_POINTS
    return GOAL_POINTS // 2 if goals else 0


def simulate_purchase(
    snapshot: Snapshot, amount_paise: int, category: Category
) -> PurchaseSimulation:
    before = calculate(snapshot)
    after = calculate(snapshot.with_expense(SpentItem(amount_paise, category, snapshot.today)))
    shortfall = max(0, -after.left_paise)

    if amount_paise <= before.safe_today_paise:
        verdict = Verdict.COMFORTABLE
    elif shortfall == 0:
        verdict = Verdict.TIGHT
    else:
        verdict = Verdict.NOT_AFFORDABLE

    return PurchaseSimulation(verdict, before, after, shortfall)
