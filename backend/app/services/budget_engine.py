"""The money engine: pure functions, whole paise, no database and no AI.

`calculate` turns a snapshot of a user's finances into every number the app shows.
Because it is pure, a recovery plan or a "what if" is previewed by changing the snapshot
and calculating again, so a preview can never disagree with the real result.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from uuid import UUID

from app.models import AdjustmentTarget, Category, Frequency
from app.services.pay_cycle import (
    PayCycle,
    cycle_containing,
    payment_dates_between,
)

FORECAST_WINDOW_DAYS = 14
LOW_CONFIDENCE_DAYS = 5
DAYS_IN_WEEK = 7


@dataclass(frozen=True, slots=True)
class SpentItem:
    amount_paise: int
    category: Category
    spent_on: date
    event_id: UUID | None = None
    label: str | None = None


@dataclass(frozen=True, slots=True)
class AutopayItem:
    id: UUID
    name: str
    amount_paise: int
    frequency: Frequency
    first_due_on: date
    cancelled_on: date | None = None


@dataclass(frozen=True, slots=True)
class GoalItem:
    id: UUID
    name: str
    target_paise: int
    saved_paise: int
    monthly_contribution_paise: int
    contributed_this_cycle_paise: int = 0
    is_paused: bool = False


@dataclass(frozen=True, slots=True)
class EventItem:
    id: UUID
    name: str
    event_date: date
    estimated_cost_paise: int
    saving_started_on: date


@dataclass(frozen=True, slots=True)
class Adjustment:
    cycle_start: date
    target: AdjustmentTarget
    target_key: str
    amount_paise: int
    reason: str


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Everything the engine needs to know, loaded once per calculation."""

    today: date
    payday: int
    monthly_income_paise: int
    tracking_started_on: date
    opening_balance_paise: int | None = None
    limits: Mapping[Category, int] = field(default_factory=dict)
    expenses: tuple[SpentItem, ...] = ()
    autopays: tuple[AutopayItem, ...] = ()
    goals: tuple[GoalItem, ...] = ()
    events: tuple[EventItem, ...] = ()
    adjustments: tuple[Adjustment, ...] = ()
    # Days nobody filled in, with the average that stands in for them.
    estimated_days: Mapping[date, int] = field(default_factory=dict)
    is_survival_mode: bool = False

    @property
    def cycle(self) -> PayCycle:
        return cycle_containing(self.today, self.payday)

    @property
    def counting_from(self) -> date:
        """First day whose spending counts: the cycle start, or the day the user joined."""
        return max(self.cycle.start, self.tracking_started_on)

    def with_adjustments(self, extra: Iterable[Adjustment]) -> "Snapshot":
        return replace(self, adjustments=(*self.adjustments, *extra))

    def with_expense(self, expense: SpentItem) -> "Snapshot":
        return replace(self, expenses=(*self.expenses, expense))


@dataclass(frozen=True, slots=True)
class CategoryStatus:
    category: Category
    spent_paise: int
    limit_paise: int | None
    base_limit_paise: int | None
    projected_paise: int

    @property
    def left_paise(self) -> int | None:
        return None if self.limit_paise is None else self.limit_paise - self.spent_paise


@dataclass(frozen=True, slots=True)
class GoalStatus:
    id: UUID
    name: str
    target_paise: int
    saved_paise: int
    planned_this_cycle_paise: int
    contributed_this_cycle_paise: int


@dataclass(frozen=True, slots=True)
class EventStatus:
    id: UUID
    name: str
    event_date: date
    estimated_cost_paise: int
    spent_paise: int
    set_aside_paise: int
    set_aside_this_cycle_paise: int


@dataclass(frozen=True, slots=True)
class Overspend:
    """`category` is None when the whole pool is overdrawn rather than one limit."""

    category: Category | None
    amount_paise: int


@dataclass(frozen=True, slots=True)
class GlidePoint:
    day: date
    planned_left_paise: int
    actual_left_paise: int | None


@dataclass(frozen=True, slots=True)
class Forecast:
    daily_average_paise: int
    projected_left_paise: int
    runs_out_on: date | None
    is_low_confidence: bool


@dataclass(frozen=True, slots=True)
class BudgetStatus:
    cycle: PayCycle
    counting_from: date
    days_left: int
    income_paise: int
    autopays_paise: int
    goals_paise: int
    events_paise: int
    adjustments_paise: int
    pool_paise: int
    spent_paise: int
    spent_today_paise: int
    left_paise: int
    daily_allowance_paise: int
    safe_today_paise: int
    safe_this_week_paise: int
    categories: tuple[CategoryStatus, ...]
    goals: tuple[GoalStatus, ...]
    events: tuple[EventStatus, ...]
    overspends: tuple[Overspend, ...]
    glide_path: tuple[GlidePoint, ...]
    forecast: Forecast


def calculate(snapshot: Snapshot) -> BudgetStatus:
    today, cycle, counting_from = snapshot.today, snapshot.cycle, snapshot.counting_from

    income = _income_this_cycle(snapshot)
    autopays = _autopays_this_cycle(snapshot)
    goals = tuple(_goal_status(goal, snapshot) for goal in snapshot.goals)
    goals_total = sum(
        max(goal.planned_this_cycle_paise, goal.contributed_this_cycle_paise) for goal in goals
    )
    events = tuple(_event_status(event, snapshot) for event in snapshot.events)
    events_total = sum(event.set_aside_this_cycle_paise for event in events)
    pool_adjustment = _adjustment_total(snapshot, AdjustmentTarget.POOL, "", cycle.start)
    pool = income - autopays - goals_total - events_total + pool_adjustment

    spent_by_day: dict[date, int] = defaultdict(int)
    for expense in _everyday_expenses(snapshot, counting_from, today):
        spent_by_day[expense.spent_on] += expense.amount_paise
    for day, amount_paise in snapshot.estimated_days.items():
        if counting_from <= day <= today:
            spent_by_day[day] += amount_paise
    spent = sum(spent_by_day.values())
    spent_today = spent_by_day[today]
    left = pool - spent

    days_left = (cycle.end - today).days + 1
    daily_allowance = max(0, left + spent_today) // days_left
    days_left_this_week = min(DAYS_IN_WEEK - today.weekday(), days_left)

    categories = _category_statuses(snapshot, days_left)
    return BudgetStatus(
        cycle=cycle,
        counting_from=counting_from,
        days_left=days_left,
        income_paise=income,
        autopays_paise=autopays,
        goals_paise=goals_total,
        events_paise=events_total,
        adjustments_paise=pool_adjustment,
        pool_paise=pool,
        spent_paise=spent,
        spent_today_paise=spent_today,
        left_paise=left,
        daily_allowance_paise=daily_allowance,
        safe_today_paise=max(0, daily_allowance - spent_today),
        safe_this_week_paise=max(0, daily_allowance * days_left_this_week - spent_today),
        categories=categories,
        goals=goals,
        events=events,
        overspends=_find_overspends(categories, left),
        glide_path=_glide_path(snapshot, pool, spent_by_day),
        forecast=_forecast(snapshot, left, days_left),
    )


def _income_this_cycle(snapshot: Snapshot) -> int:
    joined_this_cycle = snapshot.tracking_started_on >= snapshot.cycle.start
    if joined_this_cycle and snapshot.opening_balance_paise is not None:
        return snapshot.opening_balance_paise
    return _share_of_cycle(snapshot, snapshot.monthly_income_paise)


def _share_of_cycle(snapshot: Snapshot, monthly_paise: int) -> int:
    """In the month someone joins, only the days from then on are counted."""
    days_counted = (snapshot.cycle.end - snapshot.counting_from).days + 1
    return monthly_paise * days_counted // snapshot.cycle.total_days


def _autopays_this_cycle(snapshot: Snapshot) -> int:
    total = 0
    for autopay in snapshot.autopays:
        last_day = snapshot.cycle.end
        if autopay.cancelled_on is not None:
            last_day = min(last_day, autopay.cancelled_on - timedelta(days=1))
        due_dates = payment_dates_between(
            autopay.first_due_on, autopay.frequency, snapshot.counting_from, last_day
        )
        total += autopay.amount_paise * len(due_dates)
    return total


def _everyday_expenses(snapshot: Snapshot, start: date, end: date) -> list[SpentItem]:
    """Spending in the period, leaving out event spending, which events account for."""
    return [
        expense
        for expense in snapshot.expenses
        if expense.event_id is None and start <= expense.spent_on <= end
    ]


def _adjustment_total(
    snapshot: Snapshot, target: AdjustmentTarget, target_key: str, cycle_start: date
) -> int:
    return sum(
        adjustment.amount_paise
        for adjustment in snapshot.adjustments
        if adjustment.target is target
        and adjustment.target_key == target_key
        and adjustment.cycle_start == cycle_start
    )


def _goal_status(goal: GoalItem, snapshot: Snapshot) -> GoalStatus:
    remaining = max(0, goal.target_paise - goal.saved_paise)
    delay = _adjustment_total(snapshot, AdjustmentTarget.GOAL, str(goal.id), snapshot.cycle.start)
    if goal.is_paused or snapshot.is_survival_mode:
        planned = goal.contributed_this_cycle_paise
    else:
        needed_at_cycle_start = remaining + goal.contributed_this_cycle_paise
        share = _share_of_cycle(snapshot, goal.monthly_contribution_paise)
        planned = min(max(0, share + delay), needed_at_cycle_start)

    return GoalStatus(
        id=goal.id,
        name=goal.name,
        target_paise=goal.target_paise,
        saved_paise=goal.saved_paise,
        planned_this_cycle_paise=planned,
        contributed_this_cycle_paise=goal.contributed_this_cycle_paise,
    )


def _event_status(event: EventItem, snapshot: Snapshot) -> EventStatus:
    cost = event_cost(event, snapshot.adjustments)
    day_before_cycle = snapshot.cycle.start - timedelta(days=1)

    def spent_through(day: date) -> int:
        return sum(
            expense.amount_paise
            for expense in snapshot.expenses
            if expense.event_id == event.id and expense.spent_on <= day
        )

    def committed_through(day: date) -> int:
        """Money tied up by a day: what was saved so far, or what was spent if higher."""
        return max(saved_for_event(event, cost, day), spent_through(day))

    set_aside = committed_through(snapshot.cycle.end)
    return EventStatus(
        id=event.id,
        name=event.name,
        event_date=event.event_date,
        estimated_cost_paise=cost,
        spent_paise=spent_through(snapshot.today),
        set_aside_paise=set_aside,
        set_aside_this_cycle_paise=set_aside - committed_through(day_before_cycle),
    )


def event_cost(event: EventItem, adjustments: Iterable[Adjustment]) -> int:
    """The estimate, less anything a recovery plan trimmed from it."""
    trimmed = sum(
        adjustment.amount_paise
        for adjustment in adjustments
        if adjustment.target is AdjustmentTarget.EVENT and adjustment.target_key == str(event.id)
    )
    return max(0, event.estimated_cost_paise + trimmed)


def saved_for_event(event: EventItem, cost: int, day: date) -> int:
    """An even daily saving from the day the event was added until it happens."""
    if day < event.saving_started_on:
        return 0
    total_days = max(1, (event.event_date - event.saving_started_on).days + 1)
    elapsed_days = min(total_days, (day - event.saving_started_on).days + 1)
    return cost * elapsed_days // total_days


def _average_daily_spend(expenses: Iterable[SpentItem], window_days: int) -> dict[Category, int]:
    totals: dict[Category, int] = defaultdict(int)
    for expense in expenses:
        totals[expense.category] += expense.amount_paise
    return {category: total // window_days for category, total in totals.items()}


def _forecast_window(snapshot: Snapshot) -> tuple[date, int]:
    window_start = max(
        snapshot.tracking_started_on, snapshot.today - timedelta(days=FORECAST_WINDOW_DAYS - 1)
    )
    return window_start, (snapshot.today - window_start).days + 1


def _daily_averages(snapshot: Snapshot) -> dict[Category, int]:
    window_start, window_days = _forecast_window(snapshot)
    recent = _everyday_expenses(snapshot, window_start, snapshot.today)
    return _average_daily_spend(recent, window_days)


def _category_statuses(snapshot: Snapshot, days_left: int) -> tuple[CategoryStatus, ...]:
    spent: dict[Category, int] = defaultdict(int)
    for expense in _everyday_expenses(snapshot, snapshot.counting_from, snapshot.today):
        spent[expense.category] += expense.amount_paise

    averages = _daily_averages(snapshot)
    statuses = []
    for category in Category:
        base_limit = snapshot.limits.get(category)
        if base_limit is None and not spent[category]:
            continue
        limit = None
        if base_limit is not None:
            change = _adjustment_total(
                snapshot, AdjustmentTarget.CATEGORY, category.value, snapshot.cycle.start
            )
            limit = max(0, base_limit + change)
        statuses.append(
            CategoryStatus(
                category=category,
                spent_paise=spent[category],
                limit_paise=limit,
                base_limit_paise=base_limit,
                projected_paise=spent[category] + averages.get(category, 0) * (days_left - 1),
            )
        )
    return tuple(statuses)


def _find_overspends(categories: Iterable[CategoryStatus], left: int) -> tuple[Overspend, ...]:
    overspends = [
        Overspend(status.category, -status.left_paise)
        for status in categories
        if status.left_paise is not None and status.left_paise < 0
    ]
    overspends.sort(key=lambda overspend: overspend.amount_paise, reverse=True)
    if left < 0:
        overspends.insert(0, Overspend(None, -left))
    return tuple(overspends)


def _glide_path(
    snapshot: Snapshot, pool: int, spent_by_day: Mapping[date, int]
) -> tuple[GlidePoint, ...]:
    """Money planned to be left at the end of each day, next to what was really left."""
    start, end = snapshot.counting_from, snapshot.cycle.end
    total_days = (end - start).days + 1
    points = []
    actual_left = pool
    for offset in range(total_days):
        day = start + timedelta(days=offset)
        actual_left -= spent_by_day.get(day, 0)
        points.append(
            GlidePoint(
                day=day,
                planned_left_paise=max(0, pool) * (total_days - offset - 1) // total_days,
                actual_left_paise=actual_left if day <= snapshot.today else None,
            )
        )
    return tuple(points)


def _forecast(snapshot: Snapshot, left: int, days_left: int) -> Forecast:
    window_start, window_days = _forecast_window(snapshot)
    estimated = sum(
        amount for day, amount in snapshot.estimated_days.items() if day >= window_start
    )
    daily_average = sum(_daily_averages(snapshot).values()) + estimated // window_days
    future_days = days_left - 1
    runs_out_on = None
    if left <= 0:
        runs_out_on = snapshot.today
    elif daily_average and left // daily_average < future_days:
        runs_out_on = snapshot.today + timedelta(days=left // daily_average + 1)

    return Forecast(
        daily_average_paise=daily_average,
        projected_left_paise=left - daily_average * future_days,
        runs_out_on=runs_out_on,
        is_low_confidence=window_days < LOW_CONFIDENCE_DAYS,
    )
