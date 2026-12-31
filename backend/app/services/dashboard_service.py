"""Everything the dashboard shows, in one response."""

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.schemas import (
    AutopilotResponse,
    DashboardResponse,
    DayItem,
    DayRow,
    GoalResponse,
    HabitResponse,
    MoneyResponse,
    RobotMood,
    RobotNeed,
    RobotResponse,
)
from app.services.budget_engine import calculate
from app.services.finance_service import Finances
from app.services.goal_planner import Verdict
from app.services.goal_service import list_goals
from app.services.money import format_rupees
from app.services.replies import category_word, full_date
from app.services.spending_history import DAYS_PER_MONTH, DayKind, DaySpend
from app.services.suggestion_service import describe_board, recent_wins

DAYS_IN_TABLE = 14
NOT_WORTH_SAYING = 0.05
NEEDS_A_CHOICE = (Verdict.SHORT, Verdict.NOTHING_TO_SAVE)


async def build_dashboard(session: AsyncSession, finances: Finances) -> DashboardResponse:
    goals = await list_goals(session, finances)
    return DashboardResponse(
        today=finances.today,
        money=_money(finances),
        goals=goals,
        days=_day_rows(finances),
        is_today_filled=finances.days[-1].is_known,
        suggestions=describe_board(finances),
        recent_wins=await recent_wins(session, finances),
        autopilot=_autopilot(finances),
        robot=_robot(finances.user, finances, goals),
    )


def _money(finances: Finances) -> MoneyResponse:
    flow, pace = finances.plan_input.flow, finances.pace
    status = calculate(finances.snapshot()) if flow.income_paise is not None else None
    return MoneyResponse(
        income_paise=flow.income_paise,
        daily_spend_paise=pace.daily_paise,
        spending_monthly_paise=pace.monthly_paise,
        autopays_monthly_paise=flow.autopays_paise,
        saving_monthly_paise=flow.saving_paise,
        safe_today_paise=status.safe_today_paise if status else None,
        left_this_month_paise=status.left_paise if status else None,
        known_days=pace.known_days,
        days_to_learn=max(0, finances.settings.days_to_learn_pace - pace.known_days),
        is_rough_guess=flow.is_assumed,
    )


def _day_rows(finances: Finances) -> list[DayRow]:
    """The last two weeks, newest first."""
    first_day = finances.today - timedelta(days=DAYS_IN_TABLE - 1)
    rows = []
    for day in reversed(finances.days):
        if day.day < first_day:
            break
        items = [
            DayItem(
                label=expense.label or category_word(expense.category).capitalize(),
                category=expense.category,
                amount_paise=expense.amount_paise,
            )
            for expense in finances.expenses
            if expense.spent_on == day.day
        ]
        rows.append(
            DayRow(
                day=day.day,
                kind=day.kind,
                total_paise=day.total_paise,
                items=items,
                goal_days=_goal_days(finances, day),
            )
        )
    return rows


def _goal_days(finances: Finances, day: DaySpend) -> float | None:
    """Spending less than usual buys time: the difference, counted in days of saving.

    Events are planned for separately, and so are big costs in protected categories, such as
    rent. Any other big purchase did take this much time away.
    """
    flow = finances.plan_input.flow
    is_known = day.kind in (DayKind.LOGGED, DayKind.NO_SPEND)
    has_goal = any(outlook.expected_on for outlook in finances.plan.outlooks)
    if not is_known or not has_goal or flow.is_assumed or flow.saving_paise <= 0:
        return None
    daily_saving = flow.saving_paise / DAYS_PER_MONTH
    planned_big_costs = sum(
        item.amount_paise
        for item in finances.expenses
        if item.spent_on == day.day
        and item.category in finances.protected
        and item.event_id is None
        and item.amount_paise >= finances.big_purchase_from
    )
    event_costs = sum(
        item.amount_paise
        for item in finances.expenses
        if item.spent_on == day.day and item.event_id is not None
    )
    spent = day.total_paise - planned_big_costs - event_costs
    days = round((finances.pace.daily_paise - spent) / daily_saving, 1)
    return days if abs(days) > NOT_WORTH_SAYING else 0.0


def _autopilot(finances: Finances) -> AutopilotResponse:
    habits = finances.pace.habits
    autopays = finances.plan_input.flow.autopays_paise
    return AutopilotResponse(
        habits=[HabitResponse.model_validate(habit) for habit in habits],
        autopays_monthly_paise=autopays,
        autopay_count=sum(1 for item in finances.autopays if item.cancelled_on is None),
        total_monthly_paise=autopays + sum(habit.monthly_paise for habit in habits),
    )


def _robot(user: User, finances: Finances, goals: list[GoalResponse]) -> RobotResponse:
    """The one thing most worth saying right now. Always instant, so never written by AI."""
    first_name = user.display_name.split()[0]
    waiting = [goal for goal in goals if not goal.is_reached and not goal.is_paused]
    if user.monthly_income_paise is None:
        return RobotResponse(
            mood=RobotMood.CURIOUS,
            line=f"Hi {first_name}, I am Gullu! What comes in each month? "
            "That one number is all I need to start.",
            need=RobotNeed.INCOME,
        )
    if not waiting:
        reached = next((goal for goal in goals if goal.is_reached), None)
        return RobotResponse(
            mood=RobotMood.CHEERING if reached else RobotMood.CURIOUS,
            line=(
                f"You did it! {reached.name} is fully saved. What are we dreaming of next?"
                if reached
                else f"So, {first_name}, what are we saving for? Give me a name, an amount "
                "and a date, and I will do the maths."
            ),
            need=RobotNeed.GOAL,
        )

    stuck = next((goal for goal in waiting if goal.verdict in NEEDS_A_CHOICE), None)
    if stuck is not None:
        late = (
            f"At this pace it lands on {full_date(stuck.expected_on)}."
            if stuck.expected_on
            else "Right now nothing is left over to save for it."
        )
        return RobotResponse(
            mood=RobotMood.WORRIED,
            line=f"{stuck.name} does not fit by {full_date(stuck.target_date)}. {late} "
            "I found ways forward. Want to see?",
            need=RobotNeed.PLAN,
            goal_id=stuck.id,
        )
    if finances.plan_input.flow.is_assumed:
        needed = finances.settings.days_to_learn_pace - finances.pace.known_days
        days = "one more day" if needed == 1 else f"{needed} more days"
        line = (
            f"Today is written down. Remember yesterday too? {days.capitalize()} and my dates "
            "get real."
            if finances.days[-1].is_known
            else f"I am still guessing how you spend. Tell me about {days} and my dates get real."
        )
        return RobotResponse(
            mood=RobotMood.CURIOUS,
            line=line,
            need=RobotNeed.TODAY,
        )
    goal = waiting[0]
    if not finances.days[-1].is_known:
        return RobotResponse(
            mood=RobotMood.HAPPY,
            line=f"{goal.name} is on track. How did today go?",
            need=RobotNeed.TODAY,
        )
    return RobotResponse(
        mood=RobotMood.CHEERING,
        line=f"Today is written down, and {goal.name} is on track for "
        f"{full_date(goal.target_date)}. {format_rupees(goal.saved_paise)} is safe already.",
        need=RobotNeed.NOTHING,
        goal_id=goal.id,
    )
