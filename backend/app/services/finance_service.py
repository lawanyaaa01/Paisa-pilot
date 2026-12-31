"""Loads one person's money from PostgreSQL and runs the planner on it.

Every screen starts from the same `Finances`, so two screens can never disagree.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.errors import ConflictError
from app.models import (
    Autopay,
    Budget,
    BudgetAdjustment,
    Category,
    Event,
    Expense,
    Goal,
    GoalContribution,
    NoSpendDay,
    Suggestion,
    SuggestionStatus,
    User,
)
from app.services.budget_engine import (
    Adjustment,
    AutopayItem,
    EventItem,
    GoalItem,
    Snapshot,
    SpentItem,
    event_cost,
    saved_for_event,
)
from app.services.goal_planner import (
    MoneyFlow,
    Plan,
    PlanInput,
    PlannedEvent,
    PlannedGoal,
    make_plan,
)
from app.services.pay_cycle import cycle_containing, monthly_cost
from app.services.spending_history import (
    DayKind,
    DaySpend,
    SpendingPace,
    big_purchase_threshold,
    fill_days,
    history_start,
    measure_pace,
)
from app.services.suggestion_progress import promised_trims


@dataclass(frozen=True, slots=True)
class Finances:
    user: User
    today: date
    settings: Settings
    limits: dict[Category, int]
    expenses: tuple[SpentItem, ...]
    autopays: tuple[Autopay, ...]
    goals: tuple[Goal, ...]
    contributed: dict[UUID, int]
    events: tuple[EventItem, ...]
    adjustments: tuple[Adjustment, ...]
    suggestions: tuple[Suggestion, ...]
    days: tuple[DaySpend, ...]
    big_purchase_from: int
    pace: SpendingPace
    plan_input: PlanInput
    plan: Plan

    @property
    def protected(self) -> frozenset[Category]:
        return frozenset(Category(name) for name in self.user.protected_categories)

    def snapshot(self) -> Snapshot:
        """This month as the budget engine sees it, with each goal's share from the plan."""
        user = self.user
        if user.monthly_income_paise is None:
            raise ConflictError("Add your monthly income first.", "monthly_income_paise")
        shares = {outlook.goal.id: outlook.share_paise for outlook in self.plan.outlooks}
        return Snapshot(
            today=self.today,
            payday=user.payday,
            monthly_income_paise=user.monthly_income_paise,
            tracking_started_on=user.tracking_started_on,
            opening_balance_paise=user.opening_balance_paise,
            limits=self.limits,
            expenses=self.expenses,
            autopays=tuple(
                AutopayItem(
                    autopay.id,
                    autopay.name,
                    autopay.amount_paise,
                    autopay.frequency,
                    autopay.first_due_on,
                    autopay.cancelled_on,
                )
                for autopay in self.autopays
            ),
            goals=tuple(
                GoalItem(
                    goal.id,
                    goal.name,
                    goal.target_paise,
                    goal.saved_paise,
                    shares[goal.id],
                    self.contributed.get(goal.id, 0),
                    goal.is_paused,
                )
                for goal in self.goals
            ),
            events=self.events,
            adjustments=self.adjustments,
            estimated_days={
                day.day: day.total_paise for day in self.days if day.kind is DayKind.ESTIMATED
            },
            is_survival_mode=(
                user.survival_mode_until is not None and self.today <= user.survival_mode_until
            ),
        )


async def load_snapshot(session: AsyncSession, user: User, today: date) -> Snapshot:
    return (await load_finances(session, user, today)).snapshot()


async def load_finances(session: AsyncSession, user: User, today: date) -> Finances:
    settings = get_settings()
    cycle_start = cycle_containing(today, user.payday).start
    look_back_to = min(cycle_start, today - timedelta(days=settings.history_days))

    expenses = await _load_expenses(session, user.id, look_back_to)
    budgets = await session.scalars(select(Budget).where(Budget.user_id == user.id))
    autopays = await _load_owned(session, Autopay, user.id)
    goals = await _load_owned(session, Goal, user.id)
    events = await session.scalars(select(Event).where(Event.user_id == user.id))
    adjustment_rows = await session.scalars(
        select(BudgetAdjustment).where(BudgetAdjustment.user_id == user.id)
    )
    no_spend_days = await session.scalars(
        select(NoSpendDay.day).where(NoSpendDay.user_id == user.id, NoSpendDay.day >= look_back_to)
    )
    suggestions = await session.scalars(
        select(Suggestion)
        .where(
            Suggestion.user_id == user.id,
            Suggestion.status.in_((SuggestionStatus.IDEA, SuggestionStatus.ACCEPTED)),
        )
        .order_by(Suggestion.created_at, Suggestion.id)
    )

    event_items = tuple(
        EventItem(
            event.id,
            event.name,
            event.event_date,
            event.estimated_cost_paise,
            event.saving_started_on,
        )
        for event in events
    )
    adjustments = tuple(
        Adjustment(row.cycle_start, row.target, row.target_key, row.amount_paise, row.reason)
        for row in adjustment_rows
    )
    active_suggestions = tuple(suggestions)
    days, big_purchase_from, pace = read_history(
        settings, user, expenses, set(no_spend_days), today
    )
    flow = MoneyFlow(
        income_paise=user.monthly_income_paise,
        autopays_paise=sum(
            monthly_cost(autopay.amount_paise, autopay.frequency)
            for autopay in autopays
            if autopay.cancelled_on is None
        ),
        spending_paise=pace.monthly_paise,
        promised_trims_paise=promised_trims(pace, active_suggestions),
        is_assumed=pace.known_days < settings.days_to_learn_pace,
        starter_saving_percent=settings.starter_saving_percent,
    )
    plan_input = PlanInput(
        today=today,
        flow=flow,
        goals=tuple(as_planned(goal) for goal in goals),
        events=_plan_events(event_items, adjustments, expenses, today),
        buffer_percent=settings.plan_buffer_percent,
    )
    return Finances(
        user=user,
        today=today,
        settings=settings,
        limits={budget.category: budget.limit_paise for budget in budgets},
        expenses=expenses,
        autopays=autopays,
        goals=goals,
        contributed=await _contributed_since(session, user.id, cycle_start),
        events=event_items,
        adjustments=adjustments,
        suggestions=active_suggestions,
        days=days,
        big_purchase_from=big_purchase_from,
        pace=pace,
        plan_input=plan_input,
        plan=make_plan(plan_input),
    )


def read_history(
    settings: Settings,
    user: User,
    expenses: Sequence[SpentItem],
    no_spend_days: set[date],
    today: date,
) -> tuple[tuple[DaySpend, ...], int, SpendingPace]:
    start = history_start(
        {expense.spent_on for expense in expenses} | no_spend_days,
        user.tracking_started_on,
        today,
        settings.history_days,
    )
    counted = [expense for expense in expenses if expense.spent_on >= start]
    big_purchase_from = big_purchase_threshold(
        counted, user.monthly_income_paise, settings.big_purchase_income_percent
    )
    days = fill_days(
        counted, no_spend_days, start, today, settings.missing_day_average_days, big_purchase_from
    )
    pace = measure_pace(
        counted,
        days,
        big_purchase_from,
        settings.starter_trim_percent,
        settings.deepest_trim_percent,
    )
    return days, big_purchase_from, pace


def as_planned(goal: Goal) -> PlannedGoal:
    return PlannedGoal(
        id=goal.id,
        name=goal.name,
        target_paise=goal.target_paise,
        saved_paise=goal.saved_paise,
        target_date=goal.target_date,
        is_paused=goal.is_paused,
    )


def _plan_events(
    events: Sequence[EventItem],
    adjustments: Sequence[Adjustment],
    expenses: Sequence[SpentItem],
    today: date,
) -> tuple[PlannedEvent, ...]:
    """What each coming event still needs, after what was spent or already set aside for it."""
    planned = []
    for event in events:
        if event.event_date < today:
            continue
        cost = event_cost(event, adjustments)
        spent = sum(item.amount_paise for item in expenses if item.event_id == event.id)
        set_aside = saved_for_event(event, cost, today - timedelta(days=1))
        planned.append(
            PlannedEvent(event.id, event.event_date, max(0, cost - max(spent, set_aside)))
        )
    return tuple(planned)


async def _load_owned[Record: (Autopay, Goal)](
    session: AsyncSession, model: type[Record], user_id: UUID
) -> tuple[Record, ...]:
    records = await session.scalars(
        select(model).where(model.user_id == user_id).order_by(model.created_at, model.id)
    )
    return tuple(records)


async def _load_expenses(
    session: AsyncSession, user_id: UUID, look_back_to: date
) -> tuple[SpentItem, ...]:
    """Recent spending, plus all event spending because events can span many months."""
    rows = await session.execute(
        select(
            Expense.amount_paise,
            Expense.category,
            Expense.spent_on,
            Expense.event_id,
            func.coalesce(Expense.merchant, Expense.note),
        )
        .where(
            Expense.user_id == user_id,
            (Expense.spent_on >= look_back_to) | (Expense.event_id.is_not(None)),
        )
        .order_by(Expense.spent_on, Expense.created_at)
    )
    return tuple(SpentItem(*row) for row in rows)


async def _contributed_since(session: AsyncSession, user_id: UUID, day: date) -> dict[UUID, int]:
    totals: dict[UUID, int] = defaultdict(int)
    rows = await session.execute(
        select(GoalContribution.goal_id, func.sum(GoalContribution.amount_paise))
        .where(GoalContribution.user_id == user_id, GoalContribution.contributed_on >= day)
        .group_by(GoalContribution.goal_id)
    )
    for goal_id, total in rows:
        totals[goal_id] = int(total)
    return totals
