"""How an accepted idea is going, and when any idea is settled. Pure functions."""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from app.models import Autopay, Category, Goal, Suggestion, SuggestionKind, SuggestionStatus
from app.services.budget_engine import SpentItem
from app.services.pay_cycle import monthly_cost
from app.services.spending_history import DAYS_PER_MONTH, DaySpend, SpendingPace, normalise_label

TRIMS = (SuggestionKind.TRIM_HABIT, SuggestionKind.TRIM_CATEGORY)
RECENT_DAYS = 7
BLANK_DAYS_WORTH_FILLING = 2
FIRST_DAYS = "first_days"


@dataclass(frozen=True, slots=True)
class Trial:
    """An accepted trim, counted only over days that were really filled in."""

    day: int
    total_days: int
    known_days: int
    spent_paise: int
    allowed_paise: int

    @property
    def is_over(self) -> bool:
        return self.day > self.total_days

    @property
    def is_kept(self) -> bool:
        enough_days = self.known_days * 2 >= self.total_days
        return enough_days and self.spent_paise <= self.allowed_paise


def current_monthly_paise(pace: SpendingPace, suggestion: Suggestion) -> int:
    """What the habit or category costs now. Zero when it has stopped altogether."""
    if suggestion.kind is SuggestionKind.TRIM_HABIT:
        return next(
            (
                habit.monthly_paise
                for habit in pace.habits
                if normalise_label(habit.label) == suggestion.subject
                and habit.category is suggestion.category
            ),
            0,
        )
    return next(
        (item.monthly_paise for item in pace.categories if item.category is suggestion.category), 0
    )


def promised_trims(pace: SpendingPace, suggestions: Iterable[Suggestion]) -> int:
    """Saving still to come from accepted trims.

    As real spending falls it shows up in the pace itself, so the promise shrinks to match and
    nothing is counted twice. Skipping a food habit is also part of trimming food, so only the
    larger of the two counts in each category.
    """
    habits: dict[Category, int] = defaultdict(int)
    categories: dict[Category, int] = defaultdict(int)
    for item in suggestions:
        if item.status is not SuggestionStatus.ACCEPTED or item.category is None:
            continue
        if item.kind not in TRIMS:
            continue
        still_to_come = max(0, current_monthly_paise(pace, item) - item.target_paise)
        if item.kind is SuggestionKind.TRIM_HABIT:
            habits[item.category] += still_to_come
        else:
            categories[item.category] = max(categories[item.category], still_to_come)
    return sum(max(habits[name], categories[name]) for name in habits.keys() | categories.keys())


def read_trial(
    suggestion: Suggestion,
    expenses: Iterable[SpentItem],
    days: Iterable[DaySpend],
    big_purchase_from: int,
    today: date,
    total_days: int,
) -> Trial | None:
    if suggestion.accepted_on is None or suggestion.kind not in TRIMS:
        return None
    started_on = suggestion.accepted_on
    known_days = sum(1 for day in days if day.is_known and day.day >= started_on)
    spent = sum(
        item.amount_paise
        for item in expenses
        if item.spent_on >= started_on
        and item.event_id is None
        and item.amount_paise < big_purchase_from
        and item.category is suggestion.category
        and (
            suggestion.kind is SuggestionKind.TRIM_CATEGORY
            or normalise_label(item.label) == suggestion.subject
        )
    )
    return Trial(
        day=(today - started_on).days + 1,
        total_days=total_days,
        known_days=known_days,
        spent_paise=spent,
        allowed_paise=round(suggestion.target_paise * known_days / DAYS_PER_MONTH),
    )


def blank_days(days: Sequence[DaySpend], today: date) -> list[date]:
    since = today - timedelta(days=RECENT_DAYS)
    return [day.day for day in days if since <= day.day < today and not day.is_known]


def settled_status(
    suggestion: Suggestion,
    trial: Trial | None,
    pace: SpendingPace,
    days: Sequence[DaySpend],
    autopays: Mapping[UUID, Autopay],
    goals: Mapping[UUID, Goal],
    today: date,
    days_to_learn_pace: int,
) -> SuggestionStatus | None:
    """DONE or MISSED once an idea has run its course, otherwise None."""
    match suggestion.kind:
        case SuggestionKind.TRIM_HABIT | SuggestionKind.TRIM_CATEGORY:
            if trial is not None:
                if not trial.is_over:
                    return None
                return SuggestionStatus.DONE if trial.is_kept else SuggestionStatus.MISSED
            is_done = current_monthly_paise(pace, suggestion) <= suggestion.target_paise
        case SuggestionKind.REVIEW_AUTOPAY:
            autopay = autopays.get(UUID(suggestion.subject))
            is_done = (
                autopay is None
                or autopay.cancelled_on is not None
                or monthly_cost(autopay.amount_paise, autopay.frequency) < suggestion.baseline_paise
            )
        case SuggestionKind.FEED_GULLAK:
            goal = goals.get(suggestion.goal_id) if suggestion.goal_id else None
            wanted = suggestion.baseline_paise + suggestion.target_paise
            is_done = goal is None or goal.saved_paise >= wanted
        case SuggestionKind.FILL_DAYS if suggestion.subject == FIRST_DAYS:
            is_done = pace.known_days >= days_to_learn_pace
        case SuggestionKind.FILL_DAYS:
            is_done = len(blank_days(days, today)) < BLANK_DAYS_WORTH_FILLING
    return SuggestionStatus.DONE if is_done else None
