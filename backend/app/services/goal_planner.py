"""Works out whether every goal can be reached in time, and what to change when one cannot.

Pure functions: no database and no AI. The robot may only talk about numbers made here.

The main idea: money can only be saved once. All goals and planned events share one monthly
saving, and are paid for in the order they are due. When they do not all fit, the largest one
that is in the way waits, which keeps as many dates as possible (the Moore-Hodgson method).
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from enum import StrEnum
from math import ceil
from uuid import UUID

from app.models import Category
from app.services.money import PAISE_PER_RUPEE
from app.services.pay_cycle import add_months
from app.services.spending_history import DAYS_PER_MONTH, CategoryPace

LONGEST_PLAN_DAYS = 60 * 366


class Verdict(StrEnum):
    REACHED = "reached"
    PAUSED = "paused"
    ON_TRACK = "on_track"
    # Reachable, but one bad month would break it.
    TIGHT = "tight"
    SHORT = "short"
    # Spending already uses up all the income, so nothing is being saved.
    NOTHING_TO_SAVE = "nothing_to_save"
    NEEDS_INCOME = "needs_income"


class PlanChoice(StrEnum):
    MORE_TIME = "more_time"
    SMALLER_AMOUNT = "smaller_amount"
    CHANGE_HABITS = "change_habits"


@dataclass(frozen=True, slots=True)
class PlannedGoal:
    id: UUID
    name: str
    target_paise: int
    saved_paise: int
    target_date: date
    is_paused: bool = False

    @property
    def remaining_paise(self) -> int:
        return max(0, self.target_paise - self.saved_paise)


@dataclass(frozen=True, slots=True)
class PlannedEvent:
    id: UUID
    due_on: date
    remaining_paise: int


@dataclass(frozen=True, slots=True)
class MoneyFlow:
    """One normal month. `income_paise` is None until the person has told us."""

    income_paise: int | None
    autopays_paise: int
    spending_paise: int
    promised_trims_paise: int
    # True while there is too little history, and a starter saving rate stands in for it.
    is_assumed: bool
    starter_saving_percent: int

    @property
    def saving_paise(self) -> int:
        """What is left over in a normal month if the accepted ideas are kept."""
        return self.current_saving_paise + (0 if self.is_assumed else self.promised_trims_paise)

    @property
    def current_saving_paise(self) -> int:
        if self.income_paise is None:
            return 0
        after_autopays = self.income_paise - self.autopays_paise
        if self.is_assumed:
            starter = self.income_paise * self.starter_saving_percent // 100
            return min(starter, after_autopays)
        return after_autopays - self.spending_paise


@dataclass(frozen=True, slots=True)
class PlanInput:
    today: date
    flow: MoneyFlow
    goals: tuple[PlannedGoal, ...]
    events: tuple[PlannedEvent, ...]
    buffer_percent: int

    def with_goal(self, changed: PlannedGoal) -> "PlanInput":
        goals = tuple(changed if goal.id == changed.id else goal for goal in self.goals)
        return replace(self, goals=goals)

    def with_extra_saving(self, monthly_paise: int) -> "PlanInput":
        flow = replace(
            self.flow, promised_trims_paise=self.flow.promised_trims_paise + monthly_paise
        )
        return replace(self, flow=flow)

    def with_cost_today(self, amount_paise: int) -> "PlanInput":
        cost = PlannedEvent(UUID(int=0), self.today, amount_paise)
        return replace(self, events=(cost, *self.events))


@dataclass(frozen=True, slots=True)
class GoalOutlook:
    goal: PlannedGoal
    verdict: Verdict
    # When the goal is reached if nothing changes. None when it never would be.
    expected_on: date | None
    # The steady monthly amount this goal needs by itself.
    needed_monthly_paise: int
    # The part of the monthly saving that goes to this goal now.
    share_paise: int
    # How much more must be saved every month to be on time, for this goal and those before it.
    gap_monthly_paise: int


@dataclass(frozen=True, slots=True)
class Plan:
    outlooks: tuple[GoalOutlook, ...]

    def outlook(self, goal_id: UUID) -> GoalOutlook:
        return next(outlook for outlook in self.outlooks if outlook.goal.id == goal_id)


@dataclass(frozen=True, slots=True)
class _Job:
    """Something to pay for: a goal, or an event, which cannot be late."""

    id: UUID
    due_on: date
    remaining_paise: int
    can_wait: bool


def saved_after(days: int, monthly_paise: int) -> int:
    return int(monthly_paise * days / DAYS_PER_MONTH)


def days_to_save(amount_paise: int, monthly_paise: int) -> int | None:
    if amount_paise <= 0:
        return 0
    if monthly_paise <= 0:
        return None
    days = ceil(amount_paise * DAYS_PER_MONTH / monthly_paise)
    return days if days <= LONGEST_PLAN_DAYS else None


def make_plan(plan_input: PlanInput) -> Plan:
    today, monthly = plan_input.today, plan_input.flow.saving_paise
    order, waiting = _payment_order(plan_input)
    shares = _monthly_shares((*order, *waiting), today, monthly)

    before: dict[UUID, int] = {}
    total = 0
    for job in (*order, *waiting):
        before[job.id] = total
        total += job.remaining_paise

    outlooks = []
    for goal in plan_input.goals:
        needed = _monthly_need(goal.remaining_paise, _days_left(goal.target_date, today))
        if goal.is_paused or goal.remaining_paise == 0:
            verdict = Verdict.PAUSED if goal.remaining_paise else Verdict.REACHED
            outlooks.append(GoalOutlook(goal, verdict, None, needed, 0, 0))
            continue
        # A goal that has to wait still competes only with what is due before its own date.
        due_before = sum(
            job.remaining_paise
            for job in order
            if job.id != goal.id and job.due_on <= goal.target_date
        )
        days_left = _days_left(goal.target_date, today)
        must_save = _monthly_need(due_before + goal.remaining_paise, days_left)
        finish = days_to_save(before[goal.id] + goal.remaining_paise, monthly)
        expected_on = None if finish is None else today + timedelta(days=finish)
        outlooks.append(
            GoalOutlook(
                goal=goal,
                verdict=_judge(plan_input, goal, expected_on, must_save),
                expected_on=expected_on,
                needed_monthly_paise=needed,
                share_paise=shares[goal.id],
                gap_monthly_paise=max(0, must_save - monthly),
            )
        )
    return Plan(tuple(outlooks))


def total_due_before(plan_input: PlanInput, goal_id: UUID) -> int:
    """What the plan pays for before it gets to this goal."""
    order, waiting = _payment_order(plan_input)
    total = 0
    for job in (*order, *waiting):
        if job.id == goal_id:
            return total
        total += job.remaining_paise
    return 0


def _days_left(due_on: date, today: date) -> int:
    return max(1, (due_on - today).days)


def _monthly_need(amount_paise: int, days: int) -> int:
    return ceil(amount_paise * DAYS_PER_MONTH / days)


def _judge(
    plan_input: PlanInput, goal: PlannedGoal, expected_on: date | None, must_save_paise: int
) -> Verdict:
    monthly = plan_input.flow.saving_paise
    if plan_input.flow.income_paise is None:
        return Verdict.NEEDS_INCOME
    if monthly <= 0:
        return Verdict.NOTHING_TO_SAVE
    if expected_on is None or expected_on > goal.target_date:
        return Verdict.SHORT
    safe_amount = must_save_paise * (100 + plan_input.buffer_percent) // 100
    return Verdict.TIGHT if safe_amount > monthly else Verdict.ON_TRACK


def _payment_order(plan_input: PlanInput) -> tuple[list[_Job], list[_Job]]:
    """Split everything into what can be on time, in due order, and goals that must wait."""
    jobs = [
        _Job(goal.id, goal.target_date, goal.remaining_paise, can_wait=True)
        for goal in plan_input.goals
        if goal.remaining_paise and not goal.is_paused
    ]
    jobs += [
        _Job(event.id, event.due_on, event.remaining_paise, can_wait=False)
        for event in plan_input.events
        if event.remaining_paise
    ]
    jobs.sort(key=lambda job: (job.due_on, job.can_wait))

    monthly = plan_input.flow.saving_paise
    on_time: list[_Job] = []
    waiting: list[_Job] = []
    for job in jobs:
        on_time.append(job)
        while sum(item.remaining_paise for item in on_time) > saved_after(
            (job.due_on - plan_input.today).days, max(0, monthly)
        ):
            movable = [item for item in on_time if item.can_wait]
            if not movable:
                break
            largest = max(movable, key=lambda item: item.remaining_paise)
            on_time.remove(largest)
            waiting.append(largest)
    waiting.sort(key=lambda job: job.due_on)
    return on_time, waiting


def _monthly_shares(jobs: Sequence[_Job], today: date, monthly_paise: int) -> dict[UUID, int]:
    """Give each goal its steady amount in turn, until this month's saving is used up."""
    available = max(0, monthly_paise)
    shares = {}
    for job in jobs:
        steady = _monthly_need(job.remaining_paise, _days_left(job.due_on, today))
        shares[job.id] = min(steady, job.remaining_paise, available)
        available -= shares[job.id]
    return shares


# The three ways out when a goal does not fit


@dataclass(frozen=True, slots=True)
class Trim:
    category: Category
    from_paise: int
    to_paise: int
    is_from_own_weeks: bool

    @property
    def saving_paise(self) -> int:
        return self.from_paise - self.to_paise


@dataclass(frozen=True, slots=True)
class DateChange:
    name: str
    before: date | None
    after: date | None


@dataclass(frozen=True, slots=True)
class ChoicePreview:
    choice: PlanChoice
    is_available: bool
    goal: PlannedGoal
    trims: tuple[Trim, ...] = ()
    # True when trims alone meet the date the person asked for.
    keeps_date: bool = True
    other_goals: tuple[DateChange, ...] = ()

    @property
    def trimmed_monthly_paise(self) -> int:
        return sum(trim.saving_paise for trim in self.trims)


def preview_choices(
    plan_input: PlanInput,
    goal_id: UUID,
    categories: Sequence[CategoryPace],
    protected: Collection[Category],
) -> tuple[ChoicePreview, ...]:
    return tuple(
        preview_choice(plan_input, goal_id, choice, categories, protected) for choice in PlanChoice
    )


def preview_choice(
    plan_input: PlanInput,
    goal_id: UUID,
    choice: PlanChoice,
    categories: Sequence[CategoryPace],
    protected: Collection[Category],
) -> ChoicePreview:
    """Apply one choice to a copy and plan again, so a preview always matches the result."""
    before = make_plan(plan_input)
    outlook = before.outlook(goal_id)
    trims: tuple[Trim, ...] = ()
    changed_input = plan_input
    match choice:
        case PlanChoice.MORE_TIME:
            changed_goal = _with_more_time(plan_input, outlook.goal)
        case PlanChoice.SMALLER_AMOUNT:
            changed_goal = _with_smaller_amount(plan_input, outlook.goal)
        case PlanChoice.CHANGE_HABITS:
            needed = outlook.gap_monthly_paise * (100 + plan_input.buffer_percent) // 100
            trims = choose_trims(categories, protected, needed)
            saving = sum(trim.saving_paise for trim in trims)
            changed_input = plan_input.with_extra_saving(saving)
            changed_goal = _with_more_time(changed_input, outlook.goal) if trims else None

    if changed_goal is None:
        return ChoicePreview(choice, False, outlook.goal)
    after = make_plan(changed_input.with_goal(changed_goal))
    return ChoicePreview(
        choice=choice,
        is_available=True,
        goal=changed_goal,
        trims=trims,
        keeps_date=changed_goal.target_date == outlook.goal.target_date,
        other_goals=date_changes(before, after, skip=goal_id),
    )


def date_changes(before: Plan, after: Plan, skip: UUID | None = None) -> tuple[DateChange, ...]:
    earlier = {outlook.goal.id: outlook.expected_on for outlook in before.outlooks}
    return tuple(
        DateChange(outlook.goal.name, earlier[outlook.goal.id], outlook.expected_on)
        for outlook in after.outlooks
        if outlook.goal.id != skip
        and outlook.goal.id in earlier
        and outlook.expected_on != earlier[outlook.goal.id]
    )


def goal_delays(plan_input: PlanInput, amount_paise: int) -> tuple[DateChange, ...]:
    """How far each goal slips if this much is spent today on something unplanned."""
    before, after = make_plan(plan_input), make_plan(plan_input.with_cost_today(amount_paise))
    return date_changes(before, after)


def _is_on_time(plan_input: PlanInput, goal: PlannedGoal) -> bool:
    verdict = make_plan(plan_input.with_goal(goal)).outlook(goal.id).verdict
    return verdict in (Verdict.ON_TRACK, Verdict.TIGHT)


def _with_more_time(plan_input: PlanInput, goal: PlannedGoal) -> PlannedGoal | None:
    """The first month-end that works, with a little room to spare."""
    if _is_on_time(plan_input, goal):
        return goal
    padded = replace(
        goal,
        target_paise=goal.saved_paise
        + goal.remaining_paise * (100 + plan_input.buffer_percent) // 100,
    )
    expected_on = make_plan(plan_input.with_goal(padded)).outlook(goal.id).expected_on
    if expected_on is None:
        return None
    month_end = add_months(expected_on.replace(day=1), 1) - timedelta(days=1)
    while (month_end - plan_input.today).days <= LONGEST_PLAN_DAYS:
        candidate = replace(goal, target_date=max(month_end, goal.target_date))
        if _is_on_time(plan_input, candidate):
            return candidate
        month_end = add_months(month_end.replace(day=1), 2) - timedelta(days=1)
    return None


def _with_smaller_amount(plan_input: PlanInput, goal: PlannedGoal) -> PlannedGoal | None:
    """The largest round amount that fits by the date the person asked for."""
    days = (goal.target_date - plan_input.today).days
    order, _ = _payment_order(plan_input)
    due_before = sum(
        job.remaining_paise for job in order if job.id != goal.id and job.due_on <= goal.target_date
    )
    saveable = saved_after(days, max(0, plan_input.flow.saving_paise)) - due_before
    target = goal.saved_paise + saveable * 100 // (100 + plan_input.buffer_percent)
    target = round_down_nicely(target)
    if target <= goal.saved_paise or target >= goal.target_paise:
        return None
    candidate = replace(goal, target_paise=target)
    return candidate if _is_on_time(plan_input, candidate) else None


def round_down_nicely(paise: int) -> int:
    """₹3,42,150 becomes ₹3,40,000: two leading digits are enough for a target."""
    rupees = max(0, paise) // PAISE_PER_RUPEE
    step = int(10 ** max(0, len(str(rupees)) - 2))
    return rupees // step * step * PAISE_PER_RUPEE


def choose_trims(
    categories: Sequence[CategoryPace], protected: Collection[Category], needed_paise: int
) -> tuple[Trim, ...]:
    """Share the cut out by how much room each category has, never touching protected ones."""
    open_to_trim = [
        pace for pace in categories if pace.category not in protected and pace.room_paise > 0
    ]
    room = sum(pace.room_paise for pace in open_to_trim)
    if room == 0 or needed_paise <= 0:
        return ()
    trims = []
    for pace in open_to_trim:
        cut = min(pace.room_paise, ceil(needed_paise * pace.room_paise / room))
        # Whole rupees read better, and rounding the target down never saves too little.
        target = (pace.monthly_paise - cut) // PAISE_PER_RUPEE * PAISE_PER_RUPEE
        trims.append(
            Trim(pace.category, pace.monthly_paise, max(0, target), pace.is_room_from_own_weeks)
        )
    return tuple(trims)
