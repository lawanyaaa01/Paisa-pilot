"""Says in plain words what each way out of a short goal would mean.

Every sentence is built from the planner's numbers. Gemini may retell them more personally,
but this wording is always there first, so nobody waits for a slow model to make a choice.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from math import ceil

from app.services.finance_service import Finances
from app.services.goal_planner import (
    ChoicePreview,
    DateChange,
    GoalOutlook,
    PlanChoice,
    Trim,
    days_to_save,
)
from app.services.money import PAISE_PER_RUPEE, format_about, format_rupees
from app.services.replies import category_word, full_date
from app.services.spending_history import DAYS_PER_MONTH

MOST_EXAMPLES = 2
FEWEST_DAYS_SAID_IN_MONTHS = 60
FEWEST_MONTHS_SAID_IN_YEARS = 24


@dataclass(frozen=True, slots=True)
class ChoiceStory:
    headline: str
    gains: tuple[str, ...] = ()
    costs: tuple[str, ...] = ()
    daily_life: tuple[str, ...] = ()


def tell_choice(finances: Finances, outlook: GoalOutlook, preview: ChoicePreview) -> ChoiceStory:
    if not preview.is_available:
        return ChoiceStory(_why_unavailable(finances, preview.choice))
    match preview.choice:
        case PlanChoice.MORE_TIME:
            return _tell_more_time(finances, outlook, preview)
        case PlanChoice.SMALLER_AMOUNT:
            return _tell_smaller_amount(finances, outlook, preview)
        case PlanChoice.CHANGE_HABITS:
            return _tell_change_habits(finances, outlook, preview)


def _why_unavailable(finances: Finances, choice: PlanChoice) -> str:
    if choice is PlanChoice.CHANGE_HABITS:
        if finances.plan_input.flow.is_assumed:
            return "I need a few more days of your spending before I can suggest what to change."
        return "There is no spending left to trim outside the categories you protected."
    if finances.plan_input.flow.saving_paise <= 0:
        return "Nothing is left over in a normal month yet, so this alone would not help."
    if choice is PlanChoice.SMALLER_AMOUNT:
        return "Goals and plans that come before this date already use what you can save."
    return "Even with many more years this would not add up."


def _tell_more_time(
    finances: Finances, outlook: GoalOutlook, preview: ChoicePreview
) -> ChoiceStory:
    old, new = outlook.goal, preview.goal
    later = (new.target_date - old.target_date).days
    monthly = _monthly_need(finances, preview)
    return ChoiceStory(
        headline=f"Keep {format_rupees(old.target_paise)}, done by {full_date(new.target_date)}",
        gains=(
            f"You get the full {format_rupees(old.target_paise)} for {old.name}.",
            *_same_spending(finances),
            *_sooner_goals(preview.other_goals),
        ),
        costs=(
            f"{old.name} comes {_length_of(later)} later than you wanted.",
            *_later_goals(preview.other_goals),
        ),
        daily_life=(
            f"Set aside about {format_rupees(monthly)} a month for it, "
            f"or {format_rupees(_per_day(monthly))} a day.",
            _cushion(finances),
        ),
    )


def _tell_smaller_amount(
    finances: Finances, outlook: GoalOutlook, preview: ChoicePreview
) -> ChoiceStory:
    old, new = outlook.goal, preview.goal
    missing = old.target_paise - new.target_paise
    monthly = _monthly_need(finances, preview)
    top_up_days = days_to_save(missing, finances.plan_input.flow.saving_paise)
    costs = [f"{old.name} has to cost {format_rupees(missing)} less than you planned."]
    if top_up_days:
        costs.append(f"If you still want the rest, that takes {_length_of(top_up_days)} more.")
    return ChoiceStory(
        headline=f"Keep {full_date(old.target_date)}, aim for {format_rupees(new.target_paise)}",
        gains=(
            f"You are done on {full_date(old.target_date)}, exactly when you wanted.",
            *_same_spending(finances),
            *_sooner_goals(preview.other_goals),
        ),
        costs=(*costs, *_later_goals(preview.other_goals)),
        daily_life=(
            f"Set aside about {format_rupees(monthly)} a month for it, "
            f"or {format_rupees(_per_day(monthly))} a day.",
            _cushion(finances),
        ),
    )


def _tell_change_habits(
    finances: Finances, outlook: GoalOutlook, preview: ChoicePreview
) -> ChoiceStory:
    old, new = outlook.goal, preview.goal
    trimmed = format_about(preview.trimmed_monthly_paise)
    if preview.keeps_date:
        headline = f"Keep both, spend {trimmed} less a month"
        date_gain = f"You keep the full {format_rupees(old.target_paise)} and your date."
    else:
        headline = f"Spend {trimmed} less a month, reach it by {full_date(new.target_date)}"
        date_gain = (
            f"You keep the full {format_rupees(old.target_paise)}. Trimming alone does not save "
            f"the date, so it moves to {full_date(new.target_date)}."
        )
    gains = [date_gain]
    if outlook.expected_on is not None and new.target_date < outlook.expected_on:
        sooner = (outlook.expected_on - new.target_date).days
        gains.append(f"That is {_length_of(sooner)} sooner than changing nothing.")
    gains += [
        *_sooner_goals(preview.other_goals),
        f"After {old.name}, the {trimmed} a month is yours to keep.",
    ]
    return ChoiceStory(
        headline=headline,
        gains=tuple(gains),
        costs=(
            *(_tell_trim(trim) for trim in preview.trims),
            *_proof(preview.trims),
            *_later_goals(preview.other_goals),
        ),
        daily_life=(
            *_habit_examples(finances, preview.trims),
            f"Each limit goes on your board for {finances.settings.suggestion_trial_days} days, "
            "and I tell you early if one slips.",
        ),
    )


def _tell_trim(trim: Trim) -> str:
    return (
        f"{category_word(trim.category).capitalize()}: from {format_about(trim.from_paise)} down "
        f"to {format_about(trim.to_paise)} a month, "
        f"about {format_rupees(_per_day(trim.saving_paise))} less a day."
    )


def _proof(trims: Sequence[Trim]) -> list[str]:
    if all(trim.is_from_own_weeks for trim in trims):
        return ["None of this is new to you: your own lighter weeks already look like it."]
    return ["These cuts are a gentle guess until I have seen a few full weeks."]


def _habit_examples(finances: Finances, trims: Sequence[Trim]) -> list[str]:
    """What a trim means in things this person really buys."""
    examples = []
    for trim in trims:
        habit = next(
            (item for item in finances.pace.habits if item.category is trim.category), None
        )
        if habit is None:
            continue
        skips = ceil(trim.saving_paise / habit.average_paise)
        if skips >= habit.times_per_month:
            continue
        examples.append(
            f"Skipping {habit.label} {skips} of the {round(habit.times_per_month)} times "
            f"you usually have it each month covers the {category_word(trim.category)} part."
        )
    return examples[:MOST_EXAMPLES]


def _same_spending(finances: Finances) -> list[str]:
    if finances.plan_input.flow.is_assumed:
        return ["Your spending can stay as it is."]
    daily = format_about(finances.pace.daily_paise)
    return [f"Your days stay the same, at about {daily} of spending a day."]


def _sooner_goals(changes: Sequence[DateChange]) -> list[str]:
    sentences = []
    for change in changes:
        if change.after and change.before is None:
            sentences.append(f"{change.name} becomes possible by {full_date(change.after)}.")
        elif change.after and change.before and change.after < change.before:
            sooner = _length_of((change.before - change.after).days)
            sentences.append(f"{change.name} also arrives {sooner} sooner.")
    return sentences


def _later_goals(changes: Sequence[DateChange]) -> list[str]:
    sentences = []
    for change in changes:
        if change.after is None:
            sentences.append(f"{change.name} would have to wait.")
        elif change.before and change.after > change.before:
            sentences.append(
                f"{change.name} moves from {full_date(change.before)} to {full_date(change.after)}."
            )
    return sentences


def _cushion(finances: Finances) -> str:
    return (
        f"There is a {finances.settings.plan_buffer_percent}% cushion in this, "
        "so one expensive week does not break it."
    )


def _monthly_need(finances: Finances, preview: ChoicePreview) -> int:
    days = max(1, (preview.goal.target_date - finances.today).days)
    return _whole(ceil(preview.goal.remaining_paise * DAYS_PER_MONTH / days))


def _per_day(monthly_paise: int) -> int:
    return _whole(ceil(monthly_paise / DAYS_PER_MONTH))


def _whole(paise: int) -> int:
    """Round up to a whole rupee, so advice never falls a few paise short."""
    return -(-paise // PAISE_PER_RUPEE) * PAISE_PER_RUPEE


def _length_of(days: int) -> str:
    if days < FEWEST_DAYS_SAID_IN_MONTHS:
        return "1 day" if days == 1 else f"{days} days"
    months = round(days / DAYS_PER_MONTH)
    return (
        f"about {months} months"
        if months < FEWEST_MONTHS_SAID_IN_YEARS
        else (f"about {round(months / 12)} years")
    )
