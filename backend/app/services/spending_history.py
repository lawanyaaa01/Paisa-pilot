"""Turns raw expenses into what a normal day, month and habit look like for this person.

Pure functions: no database and no AI. Three rules keep the averages honest:

- A day nobody filled in counts as the average of the days known just before it.
- A rare big purchase, such as rent or a phone, is counted by the month, not by the day.
- Event spending is left out, because events are planned for separately.
"""

import re
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from statistics import median, quantiles

from app.models import Category
from app.services.budget_engine import SpentItem
from app.services.money import PAISE_PER_RUPEE

DAYS_PER_MONTH = 365.25 / 12
DAYS_PER_WEEK = 7
# Days logged before joining count as history until there is a gap longer than this.
LONGEST_GAP_BEFORE_JOINING = 3
# Tukey's rule for a far outlier, and the sample it needs before it means anything.
OUTLIER_SPREAD = 3
OUTLIER_SAMPLE = 8
BIG_PURCHASE_IN_NORMAL_DAYS = 5
WEEKS_FOR_A_LEAN_WEEK = 3
KNOWN_DAYS_FOR_A_WEEK = 5
KNOWN_DAYS_FOR_A_HABIT = 7
HABIT_SHORTEST_COUNT = 4
HABIT_LONGEST_WAIT_DAYS = 10
LONGEST_HABIT_NAME = 80


class DayKind(StrEnum):
    LOGGED = "logged"
    NO_SPEND = "no_spend"
    # Never filled in, so the recent average stands in for it.
    ESTIMATED = "estimated"
    # Today, before anything is written down.
    OPEN = "open"
    # A missed day with nothing known before it, so nothing can be assumed.
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class DaySpend:
    day: date
    kind: DayKind
    total_paise: int
    everyday_paise: int

    @property
    def counts(self) -> bool:
        return self.kind in (DayKind.LOGGED, DayKind.NO_SPEND, DayKind.ESTIMATED)

    @property
    def is_known(self) -> bool:
        return self.kind in (DayKind.LOGGED, DayKind.NO_SPEND)


@dataclass(frozen=True, slots=True)
class CategoryPace:
    category: Category
    monthly_paise: int
    # What could go, judged by this person's own lighter weeks.
    room_paise: int
    is_room_from_own_weeks: bool


@dataclass(frozen=True, slots=True)
class Habit:
    """Something bought again and again, usually without thinking about it."""

    label: str
    category: Category
    times_per_month: float
    average_paise: int
    # What it costs most often, for adding it again with one tap.
    usual_paise: int
    monthly_paise: int


@dataclass(frozen=True, slots=True)
class SpendingPace:
    known_days: int
    estimated_days: int
    daily_paise: int
    big_purchases_monthly_paise: int
    categories: tuple[CategoryPace, ...]
    habits: tuple[Habit, ...]

    @property
    def monthly_paise(self) -> int:
        return round(self.daily_paise * DAYS_PER_MONTH) + self.big_purchases_monthly_paise


def history_start(
    logged_days: Collection[date], joined_on: date, today: date, history_days: int
) -> date:
    """The first day that counts, reaching back before joining while the log has no big gaps."""
    earliest_allowed = today - timedelta(days=history_days)
    start = min(joined_on, today)
    for day in sorted((day for day in logged_days if day < start), reverse=True):
        if (start - day).days > LONGEST_GAP_BEFORE_JOINING:
            break
        start = day
    return max(start, earliest_allowed)


def fill_days(
    expenses: Iterable[SpentItem],
    no_spend_days: Collection[date],
    start: date,
    today: date,
    average_days: int,
    big_purchase_from: int,
) -> tuple[DaySpend, ...]:
    totals: dict[date, int] = defaultdict(int)
    everyday: dict[date, int] = defaultdict(int)
    for expense in expenses:
        totals[expense.spent_on] += expense.amount_paise
        if expense.event_id is None and expense.amount_paise < big_purchase_from:
            everyday[expense.spent_on] += expense.amount_paise

    days: list[DaySpend] = []
    recent_known: list[int] = []
    for offset in range((today - start).days + 1):
        day = start + timedelta(days=offset)
        if day in totals:
            entry = DaySpend(day, DayKind.LOGGED, totals[day], everyday[day])
        elif day in no_spend_days:
            entry = DaySpend(day, DayKind.NO_SPEND, 0, 0)
        elif day == today:
            entry = DaySpend(day, DayKind.OPEN, 0, 0)
        elif recent_known:
            window = recent_known[-average_days:]
            average = sum(window) // len(window)
            entry = DaySpend(day, DayKind.ESTIMATED, average, average)
        else:
            entry = DaySpend(day, DayKind.UNKNOWN, 0, 0)
        if entry.is_known:
            recent_known.append(entry.everyday_paise)
        days.append(entry)
    return tuple(days)


def big_purchase_threshold(
    expenses: Sequence[SpentItem], income_paise: int | None, income_percent: int
) -> int:
    """An amount from which one purchase says nothing about a normal day.

    It has to stand out from the person's other purchases and also be large next to their
    income, so a ₹300 dinner among ₹20 chais stays an everyday expense.
    """
    amounts = [expense.amount_paise for expense in expenses if expense.event_id is None]
    if income_paise:
        floor = income_paise * income_percent // 100
    elif amounts:
        by_day: dict[date, int] = defaultdict(int)
        for expense in expenses:
            by_day[expense.spent_on] += expense.amount_paise
        floor = round(median(by_day.values()) * BIG_PURCHASE_IN_NORMAL_DAYS)
    else:
        return 1
    if len(amounts) < OUTLIER_SAMPLE:
        return max(1, floor)
    lower, _, upper = quantiles(amounts, n=4, method="inclusive")
    return max(1, floor, round(upper + OUTLIER_SPREAD * (upper - lower)))


def measure_pace(
    expenses: Sequence[SpentItem],
    days: Sequence[DaySpend],
    big_purchase_from: int,
    starter_trim_percent: int,
    deepest_trim_percent: int,
) -> SpendingPace:
    """Average the finished days. Today is left out because it is not over."""
    first_known = next((index for index, day in enumerate(days) if day.is_known), len(days))
    days = days[first_known:]
    finished = [day for day in days[:-1] if day.counts]
    # Today's big purchases do count: the money is gone whether or not the day is over.
    in_history = [
        expense
        for expense in expenses
        if expense.event_id is None and days and expense.spent_on >= days[0].day
    ]
    everyday = [item for item in in_history if item.amount_paise < big_purchase_from]
    big_total = sum(
        item.amount_paise for item in in_history if item.amount_paise >= big_purchase_from
    )
    daily = sum(day.everyday_paise for day in finished) // len(finished) if finished else 0
    # With less than a month of history, assume a big purchase happens once a month.
    months = max(1.0, len(days) / DAYS_PER_MONTH)

    return SpendingPace(
        known_days=sum(1 for day in finished if day.is_known),
        estimated_days=sum(1 for day in finished if not day.is_known),
        daily_paise=daily,
        big_purchases_monthly_paise=round(big_total / months),
        categories=_category_paces(
            everyday, days, daily, starter_trim_percent, deepest_trim_percent
        ),
        habits=_find_habits(everyday, sum(1 for day in days if day.is_known)),
    )


def _category_paces(
    everyday: Sequence[SpentItem],
    days: Sequence[DaySpend],
    daily_paise: int,
    starter_trim_percent: int,
    deepest_trim_percent: int,
) -> tuple[CategoryPace, ...]:
    totals: dict[Category, int] = defaultdict(int)
    for expense in everyday:
        totals[expense.category] += expense.amount_paise
    everything = sum(totals.values())
    if everything == 0:
        return ()

    weeks = _complete_weeks(days)
    paces = []
    for category, total in totals.items():
        # Estimated days have no categories, so each one takes its usual share of the average.
        monthly = round(daily_paise * DAYS_PER_MONTH * total / everything)
        if len(weeks) >= WEEKS_FOR_A_LEAN_WEEK:
            # Shopping can be zero for weeks, but giving it up for good would not last.
            deepest = monthly * deepest_trim_percent // 100
            room = min(deepest, _room_from_lean_weeks(everyday, category, weeks))
        else:
            room = monthly * starter_trim_percent // 100
        paces.append(CategoryPace(category, monthly, room, len(weeks) >= WEEKS_FOR_A_LEAN_WEEK))
    return tuple(sorted(paces, key=lambda pace: pace.monthly_paise, reverse=True))


def _complete_weeks(days: Sequence[DaySpend]) -> list[tuple[date, date]]:
    """Blocks of seven finished days, newest first, with enough of them really logged."""
    finished = list(days[:-1])
    weeks = []
    while len(finished) >= DAYS_PER_WEEK:
        week, finished = finished[-DAYS_PER_WEEK:], finished[:-DAYS_PER_WEEK]
        if sum(1 for day in week if day.is_known) >= KNOWN_DAYS_FOR_A_WEEK:
            weeks.append((week[0].day, week[-1].day))
    return weeks


def _room_from_lean_weeks(
    everyday: Sequence[SpentItem], category: Category, weeks: Sequence[tuple[date, date]]
) -> int:
    """How far a normal week sits above this person's own lighter weeks, per month.

    The lighter weeks are the lowest quarter. They prove the lower amount is possible.
    """
    spent = [
        sum(
            item.amount_paise
            for item in everyday
            if item.category is category and start <= item.spent_on <= end
        )
        for start, end in weeks
    ]
    lean, _, _ = quantiles(spent, n=4, method="inclusive")
    weekly_room = max(0.0, sum(spent) / len(spent) - lean)
    return round(weekly_room * DAYS_PER_MONTH / DAYS_PER_WEEK)


def _find_habits(everyday: Sequence[SpentItem], known_days: int) -> tuple[Habit, ...]:
    if known_days < KNOWN_DAYS_FOR_A_HABIT:
        return ()
    groups: dict[tuple[str, Category], list[SpentItem]] = defaultdict(list)
    for expense in everyday:
        key = normalise_label(expense.label)
        if key:
            groups[key, expense.category].append(expense)

    needed = max(HABIT_SHORTEST_COUNT, known_days // HABIT_LONGEST_WAIT_DAYS)
    # Counted over the days that were filled in, because blank days hide what was bought.
    months = known_days / DAYS_PER_MONTH
    habits = [
        Habit(
            label=max(items, key=lambda item: item.spent_on).label or key,
            category=category,
            times_per_month=round(len(items) / months, 1),
            average_paise=sum(item.amount_paise for item in items) // len(items),
            usual_paise=_usual_amount([item.amount_paise for item in items]),
            monthly_paise=round(sum(item.amount_paise for item in items) / months),
        )
        for (key, category), items in groups.items()
        if len({item.spent_on for item in items}) >= needed
    ]
    return tuple(sorted(habits, key=lambda habit: habit.monthly_paise, reverse=True))


def usual_amounts(expenses: Iterable[SpentItem]) -> dict[str, int]:
    """What each repeated purchase normally costs, for when someone says only "had my chai"."""
    amounts: dict[str, list[int]] = defaultdict(list)
    for expense in expenses:
        if key := normalise_label(expense.label):
            amounts[key].append(expense.amount_paise)
    return {key: _usual_amount(paid) for key, paid in amounts.items() if len(paid) > 1}


def _usual_amount(amounts: list[int]) -> int:
    whole = round(median(amounts) / PAISE_PER_RUPEE) * PAISE_PER_RUPEE
    return max(whole, PAISE_PER_RUPEE)


def normalise_label(label: str | None) -> str:
    """ "Chai x2 " and "chai" are the same habit."""
    words = re.sub(r"[^\w\u0900-\u097F]+|\d+", " ", (label or "").lower()).split()
    return " ".join(word for word in words if len(word) > 1)[:LONGEST_HABIT_NAME]
