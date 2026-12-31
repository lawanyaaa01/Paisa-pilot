"""Finds the few changes that would help this person most. Rules only, no AI.

Each idea already carries its numbers and plain wording, so it can be shown at once. Gemini
may word it better later, but it can never change what the idea is or what it is worth.
"""

from collections.abc import Collection
from dataclasses import dataclass
from math import ceil
from uuid import UUID

from app.models import Autopay, Category, SuggestionKind
from app.schemas import AutopayFlag
from app.services.finance_service import Finances
from app.services.goal_planner import GoalOutlook, Verdict, make_plan
from app.services.money import PAISE_PER_RUPEE, format_about, format_rupees
from app.services.pay_cycle import monthly_cost
from app.services.plan_service import autopay_flags
from app.services.replies import category_word
from app.services.spending_history import CategoryPace, normalise_label
from app.services.suggestion_progress import BLANK_DAYS_WORTH_FILLING, FIRST_DAYS, blank_days

# Skipping one named thing is easier than cutting a whole category, so it may save half as much.
HABIT_ADVANTAGE = 2

Subject = tuple[SuggestionKind, str]


@dataclass(frozen=True, slots=True)
class Idea:
    kind: SuggestionKind
    subject: str
    title: str
    reason: str
    steps: tuple[str, ...]
    goal_id: UUID | None = None
    category: Category | None = None
    baseline_paise: int = 0
    target_paise: int = 0
    days_sooner: int = 0


def main_goal(finances: Finances) -> GoalOutlook | None:
    """The unfinished goal that is due first."""
    waiting = [
        outlook
        for outlook in finances.plan.outlooks
        if outlook.verdict not in (Verdict.REACHED, Verdict.PAUSED)
    ]
    return min(waiting, key=lambda outlook: outlook.goal.target_date, default=None)


def find_ideas(finances: Finances, skip: Collection[Subject]) -> list[Idea]:
    """Best first. `skip` holds what is already on the board or was settled recently."""
    ideas = [
        *_first_days(finances),
        *_feed_gullak(finances),
        *_fill_days(finances),
        *sorted(
            [*_trim_habits(finances), *_trim_categories(finances), *_review_autopays(finances)],
            key=_usefulness,
            reverse=True,
        ),
    ]
    busy_categories = {subject for kind, subject in skip if kind is SuggestionKind.TRIM_CATEGORY}
    fresh: list[Idea] = []
    for idea in ideas:
        # Two ideas about the same category would feel like nagging, and overlap in saving.
        if (idea.kind, idea.subject) in skip or (idea.category in busy_categories):
            continue
        fresh.append(idea)
        if idea.category is not None:
            busy_categories.add(idea.category)
    return fresh


def _usefulness(idea: Idea) -> int:
    saving = idea.baseline_paise - idea.target_paise
    return saving * HABIT_ADVANTAGE if idea.kind is SuggestionKind.TRIM_HABIT else saving


def days_sooner(finances: Finances, monthly_paise: int) -> int:
    """How much earlier the main goal is reached if this much more is saved every month."""
    goal = main_goal(finances)
    if goal is None or goal.expected_on is None:
        return 0
    changed = make_plan(finances.plan_input.with_extra_saving(monthly_paise))
    expected_on = changed.outlook(goal.goal.id).expected_on
    return max(0, (goal.expected_on - expected_on).days) if expected_on else 0


def _payoff(finances: Finances, monthly_paise: int, doing_it: str = "That") -> str:
    goal = main_goal(finances)
    saving = f"{doing_it} keeps {format_about(monthly_paise)} a month with you"
    if goal is None:
        return f"{saving}."
    sooner = days_sooner(finances, monthly_paise)
    if sooner:
        unit = "day" if sooner == 1 else "days"
        return f"{saving} and brings {goal.goal.name} {sooner} {unit} closer."
    return f"{saving}, which can go to {goal.goal.name}."


def _open_paces(finances: Finances) -> dict[Category, CategoryPace]:
    return {
        pace.category: pace
        for pace in finances.pace.categories
        if pace.category not in finances.protected and pace.room_paise > 0
    }


def _trim_habits(finances: Finances) -> list[Idea]:
    paces = _open_paces(finances)
    ideas = []
    for habit in finances.pace.habits:
        pace = paces.get(habit.category)
        if pace is None:
            continue
        room = habit.monthly_paise * pace.room_paise // pace.monthly_paise
        skips = min(ceil(room / habit.average_paise), int(habit.times_per_month) - 1)
        if skips < 1:
            continue
        saving = skips * habit.average_paise
        price = format_about(habit.average_paise)
        ideas.append(
            Idea(
                kind=SuggestionKind.TRIM_HABIT,
                subject=normalise_label(habit.label),
                title=f"Skip {habit.label} {_times(skips)} a month",
                reason=(
                    f"It happens about {round(habit.times_per_month)} times a month at {price}, "
                    f"which adds up to {format_about(habit.monthly_paise)}. "
                    + _payoff(finances, saving, f"Skipping {skips}")
                ),
                steps=(
                    "Choose the days you will still have it, and enjoy those fully.",
                    f"On a day you skip it, put {price} in your gullak instead.",
                    "Write it down either way, so the score stays honest.",
                ),
                category=habit.category,
                baseline_paise=habit.monthly_paise,
                target_paise=habit.monthly_paise - saving,
                days_sooner=days_sooner(finances, saving),
            )
        )
    return ideas


def _times(count: int) -> str:
    return {1: "once", 2: "twice"}.get(count, f"{count} times")


def _trim_categories(finances: Finances) -> list[Idea]:
    ideas = []
    for pace in _open_paces(finances).values():
        target = pace.monthly_paise - pace.room_paise
        name = category_word(pace.category)
        proof = (
            "Your own lighter weeks already run at that pace, so you know it works."
            if pace.is_room_from_own_weeks
            else "It is a gentle first cut until I know your lighter weeks."
        )
        ideas.append(
            Idea(
                kind=SuggestionKind.TRIM_CATEGORY,
                subject=pace.category.value,
                title=f"Bring {name} to {format_rupees(_whole_rupees(target))} a month",
                reason=(
                    f"You spend about {format_rupees(_whole_rupees(pace.monthly_paise))} "
                    f"a month on {name}. {proof} " + _payoff(finances, pace.room_paise)
                ),
                steps=(
                    f"Look at the {name} score here before you spend on it.",
                    "Plan the one you will enjoy most this week, and let the rest go.",
                    "Tell me your day each evening, so I can warn you early.",
                ),
                category=pace.category,
                baseline_paise=pace.monthly_paise,
                target_paise=_whole_rupees(target),
                days_sooner=days_sooner(finances, pace.room_paise),
            )
        )
    return ideas


def _whole_rupees(paise: int) -> int:
    return paise // PAISE_PER_RUPEE * PAISE_PER_RUPEE


def _review_autopays(finances: Finances) -> list[Idea]:
    return [
        _autopay_idea(finances, autopay, flags)
        for autopay in finances.autopays
        if (flags := autopay_flags(autopay, finances.today))
    ]


def _autopay_idea(finances: Finances, autopay: Autopay, flags: Collection[AutopayFlag]) -> Idea:
    cost = monthly_cost(autopay.amount_paise, autopay.frequency)
    if AutopayFlag.POSSIBLY_UNUSED in flags:
        problem = f"You have not used {autopay.name} for a while, and it still takes"
    else:
        problem = f"{autopay.name} raised its price. It now takes"
    return Idea(
        kind=SuggestionKind.REVIEW_AUTOPAY,
        subject=str(autopay.id),
        title=f"Decide if {autopay.name} is worth it",
        reason=f"{problem} {format_rupees(cost)} a month. " + _payoff(finances, cost, "Cancelling"),
        steps=(
            "Think of the last time you were glad to have it.",
            "If nothing comes to mind, cancel it in the app you pay from.",
            "Mark it cancelled in Plan, and your goal date moves by itself.",
        ),
        category=None,
        baseline_paise=cost,
        target_paise=0,
        days_sooner=days_sooner(finances, cost),
    )


def _feed_gullak(finances: Finances) -> list[Idea]:
    outlook = main_goal(finances)
    # While the saving is only a guess, asking for a sum of money would be too bold.
    if outlook is None or finances.plan_input.flow.is_assumed:
        return []
    goal = outlook.goal
    already = finances.contributed.get(goal.id, 0)
    due = _whole_rupees(outlook.share_paise - already)
    if due <= 0:
        return []
    return [
        Idea(
            kind=SuggestionKind.FEED_GULLAK,
            subject=str(goal.id),
            title=f"Put {format_rupees(due)} in {goal.name}",
            reason=(
                "This is its share for the month. Money that is already set aside "
                "cannot be spent by accident."
            ),
            steps=(
                "Move it to a savings account you do not pay from.",
                "Tap Add money on the goal, so your date stays right.",
            ),
            goal_id=goal.id,
            baseline_paise=goal.saved_paise,
            target_paise=due,
        )
    ]


def _first_days(finances: Finances) -> list[Idea]:
    needed = finances.settings.days_to_learn_pace - finances.pace.known_days
    if needed <= 0:
        return []
    days = "one more day" if needed == 1 else f"{needed} days"
    return [
        Idea(
            kind=SuggestionKind.FILL_DAYS,
            subject=FIRST_DAYS,
            title=f"Show me {days} of your life",
            reason=(
                "Right now I am guessing how you spend. After that I can spot what leaves "
                "your pocket out of habit, and your goal dates become real."
            ),
            steps=(
                "Start with today. Talk to me like you would to a friend.",
                "Remember yesterday too? Say it, and I put it on the right day.",
                "Old bills and tickets in your gallery count as well.",
            ),
        )
    ]


def _fill_days(finances: Finances) -> list[Idea]:
    blanks = blank_days(finances.days, finances.today)
    if len(blanks) < BLANK_DAYS_WORTH_FILLING:
        return []
    return [
        Idea(
            kind=SuggestionKind.FILL_DAYS,
            subject=SuggestionKind.FILL_DAYS.value,
            title=f"Fill in {len(blanks)} blank days",
            reason=(
                "I am using your recent average for them. "
                "The real numbers would make your goal date more exact."
            ),
            steps=(
                "Tap a blank day in the table below.",
                "Say what you remember in one go. Rough is fine.",
            ),
        )
    ]
