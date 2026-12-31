"""Goals: checking them, planning them, and applying the way out the person picks."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache import hash_key
from app.errors import ConflictError, InvalidInputError
from app.models import (
    Goal,
    GoalContribution,
    Suggestion,
    SuggestionKind,
    SuggestionStatus,
    User,
    Writer,
)
from app.schemas import (
    ChoiceStoryResponse,
    GoalCheck,
    GoalCreate,
    GoalPlanResponse,
    GoalPreviewResponse,
    GoalResponse,
    GoalUpdate,
    PlanBasisResponse,
    PlanChoiceResponse,
    SavedPoint,
    TrimResponse,
)
from app.services.finance_service import Finances, load_finances
from app.services.goal_planner import (
    ChoicePreview,
    GoalOutlook,
    PlanChoice,
    PlannedGoal,
    Trim,
    Verdict,
    make_plan,
    preview_choice,
    preview_choices,
    total_due_before,
)
from app.services.goal_story import tell_choice
from app.services.money import format_rupees
from app.services.records import apply_changes, get_owned
from app.services.replies import category_word, full_date
from app.services.spending_history import DAYS_PER_MONTH

ALREADY_FINE = (Verdict.ON_TRACK, Verdict.TIGHT, Verdict.REACHED, Verdict.PAUSED)


class ToldChoices(BaseModel):
    """The three stories, as Gemini returns them and as they are kept on the goal."""

    more_time: ChoiceStoryResponse
    smaller_amount: ChoiceStoryResponse
    change_habits: ChoiceStoryResponse


async def check_goal(
    session: AsyncSession, user: User, request: GoalCheck, today: date
) -> GoalPreviewResponse:
    """Judge a goal that has not been saved yet, next to everything else being saved for."""
    _reject_past_date(request.target_date, today)
    finances = await load_finances(session, user, today)
    candidate = PlannedGoal(
        uuid4(), "", request.target_paise, request.saved_paise, request.target_date
    )
    plan_input = replace(finances.plan_input, goals=(*finances.plan_input.goals, candidate))
    outlook = make_plan(plan_input).outlook(candidate.id)
    return GoalPreviewResponse(
        verdict=outlook.verdict,
        expected_on=outlook.expected_on,
        needed_monthly_paise=outlook.needed_monthly_paise,
        saving_monthly_paise=max(0, plan_input.flow.saving_paise),
        gap_monthly_paise=outlook.gap_monthly_paise,
        is_rough_guess=plan_input.flow.is_assumed,
    )


async def create_goal(session: AsyncSession, user: User, request: GoalCreate, today: date) -> Goal:
    _reject_past_date(request.target_date, today)
    goal = Goal(user_id=user.id, **request.model_dump())
    session.add(goal)
    # A new goal changes what is worth suggesting, so the robot looks again straight away.
    user.last_coached_on = None
    await session.commit()
    return goal


async def update_goal(
    session: AsyncSession, user_id: UUID, goal_id: UUID, changes: GoalUpdate, today: date
) -> Goal:
    goal = await get_owned(session, Goal, goal_id, user_id)
    if changes.target_date is not None:
        _reject_past_date(changes.target_date, today)
    apply_changes(goal, changes)
    await session.commit()
    return goal


async def delete_goal(session: AsyncSession, user_id: UUID, goal_id: UUID) -> None:
    await session.delete(await get_owned(session, Goal, goal_id, user_id))
    await session.commit()


async def add_contribution(
    session: AsyncSession, user_id: UUID, goal_id: UUID, amount_paise: int, today: date
) -> None:
    goal = await get_owned(session, Goal, goal_id, user_id)
    session.add(
        GoalContribution(
            user_id=user_id, goal_id=goal.id, amount_paise=amount_paise, contributed_on=today
        )
    )
    # Added in SQL, so two contributions at the same moment are both counted.
    await session.execute(
        update(Goal).where(Goal.id == goal.id).values(saved_paise=Goal.saved_paise + amount_paise)
    )
    await session.commit()
    await session.refresh(goal)


async def list_goals(session: AsyncSession, finances: Finances) -> list[GoalResponse]:
    """Unfinished goals first, in the order they are due."""
    steps = await _contributions(session, finances.user.id)
    goals = [_describe(finances, goal, steps.get(goal.id, [])) for goal in finances.goals]
    return sorted(goals, key=lambda goal: (goal.is_reached, goal.target_date))


async def read_goal(session: AsyncSession, user: User, goal_id: UUID, today: date) -> GoalResponse:
    await get_owned(session, Goal, goal_id, user.id)
    goals = await list_goals(session, await load_finances(session, user, today))
    return next(goal for goal in goals if goal.id == goal_id)


async def read_plan(
    session: AsyncSession, user: User, goal_id: UUID, today: date
) -> GoalPlanResponse:
    goal = await get_owned(session, Goal, goal_id, user.id)
    finances = await load_finances(session, user, today)
    steps = await _contributions(session, user.id)
    choices = _choices(finances, goal_id)
    is_told = goal.explanation is not None and goal.explanation_key == explanation_key(
        finances, choices
    )
    if is_told:
        told = ToldChoices.model_validate(goal.explanation)
        for choice in choices:
            choice.story = getattr(told, choice.choice.value)
    return GoalPlanResponse(
        goal=_describe(finances, goal, steps.get(goal.id, [])),
        basis=_basis(finances, goal_id),
        choices=choices,
        protected_categories=sorted(finances.protected),
        written_by=Writer.GEMINI if is_told else Writer.TEMPLATE,
        can_be_personalised=bool(choices) and not is_told,
    )


async def apply_choice(
    session: AsyncSession, user: User, goal_id: UUID, choice: PlanChoice, today: date
) -> None:
    # Locking the user makes a double tap wait, then find the goal already on track.
    await session.execute(select(User.id).where(User.id == user.id).with_for_update())
    goal = await get_owned(session, Goal, goal_id, user.id)
    finances = await load_finances(session, user, today)
    if finances.plan.outlook(goal_id).verdict in ALREADY_FINE:
        raise ConflictError("This goal is already on track, so nothing needs to change.")
    preview = preview_choice(
        finances.plan_input, goal_id, choice, finances.pace.categories, finances.protected
    )
    if not preview.is_available:
        raise ConflictError("This choice does not work for this goal any more.", "choice")

    goal.target_paise = preview.goal.target_paise
    goal.target_date = preview.goal.target_date
    for old in finances.suggestions:
        if preview.trims and old.kind is SuggestionKind.TRIM_CATEGORY:
            # Replaced by the new trims below, which already include what it promised.
            old.status = SuggestionStatus.DISMISSED
            old.settled_on = today
    session.add_all(_as_promise(user, goal, trim, preview, finances) for trim in preview.trims)
    await session.commit()


def _as_promise(
    user: User, goal: Goal, trim: Trim, preview: ChoicePreview, finances: Finances
) -> Suggestion:
    """A trim the person agreed to. It sits on the board as an accepted idea."""
    name = category_word(trim.category)
    limit = format_rupees(trim.to_paise)
    return Suggestion(
        user_id=user.id,
        goal_id=goal.id,
        kind=SuggestionKind.TRIM_CATEGORY,
        status=SuggestionStatus.ACCEPTED,
        subject=trim.category.value,
        title=f"Keep {name} at {limit} a month",
        reason=f"You chose this to reach {goal.name} by {full_date(preview.goal.target_date)}.",
        steps=[
            f"Look at the {name} score here before you spend on it.",
            "Fill in each day, so I can warn you while there is still time.",
        ],
        written_by=Writer.TEMPLATE,
        category=trim.category,
        baseline_paise=trim.from_paise,
        target_paise=trim.to_paise,
        accepted_on=finances.today,
    )


def _choices(finances: Finances, goal_id: UUID) -> list[PlanChoiceResponse]:
    outlook = finances.plan.outlook(goal_id)
    if outlook.verdict in (*ALREADY_FINE, Verdict.NEEDS_INCOME):
        return []
    previews = preview_choices(
        finances.plan_input, goal_id, finances.pace.categories, finances.protected
    )
    return [
        PlanChoiceResponse(
            choice=preview.choice,
            is_available=preview.is_available,
            target_paise=preview.goal.target_paise,
            target_date=preview.goal.target_date,
            keeps_date=preview.keeps_date,
            trims=[TrimResponse.model_validate(trim) for trim in preview.trims],
            story=ChoiceStoryResponse.model_validate(tell_choice(finances, outlook, preview)),
        )
        for preview in previews
    ]


def explanation_key(finances: Finances, choices: Sequence[PlanChoiceResponse]) -> str:
    """Changes when any number in the stories does, so an old retelling is never shown."""
    return hash_key(finances.user.language.value, *(choice.model_dump_json() for choice in choices))


def explanation_facts(finances: Finances, goal_id: UUID) -> tuple[str, dict[str, Any]] | None:
    """What Gemini is told about a short goal, or None when there is nothing to explain."""
    choices = _choices(finances, goal_id)
    if not choices:
        return None
    outlook = finances.plan.outlook(goal_id)
    facts = {
        "goal": outlook.goal.name,
        "wanted_by": full_date(outlook.goal.target_date),
        "still_to_save": format_rupees(outlook.goal.remaining_paise),
        "repeated_purchases": [
            {
                "what": habit.label,
                "times_a_month": round(habit.times_per_month),
                "each": format_rupees(habit.average_paise),
            }
            for habit in finances.pace.habits
        ],
        "stories": {choice.choice.value: choice.story.model_dump() for choice in choices},
    }
    return explanation_key(finances, choices), facts


def _describe(
    finances: Finances, goal: Goal, contributions: Sequence[tuple[date, int]]
) -> GoalResponse:
    outlook: GoalOutlook = finances.plan.outlook(goal.id)
    is_reached = goal.saved_paise >= goal.target_paise
    started_on = goal.created_at.astimezone(finances.settings.zone).date()
    return GoalResponse(
        id=goal.id,
        name=goal.name,
        target_paise=goal.target_paise,
        saved_paise=goal.saved_paise,
        target_date=goal.target_date,
        started_on=min(started_on, finances.today),
        is_paused=goal.is_paused,
        is_reached=is_reached,
        note_to_future_self=goal.note_to_future_self if is_reached else None,
        verdict=outlook.verdict,
        expected_on=outlook.expected_on,
        needed_monthly_paise=outlook.needed_monthly_paise,
        share_paise=outlook.share_paise,
        gap_monthly_paise=outlook.gap_monthly_paise,
        contributed_this_month_paise=finances.contributed.get(goal.id, 0),
        saved_history=_history(goal, started_on, contributions),
    )


def _history(
    goal: Goal, started_on: date, contributions: Sequence[tuple[date, int]]
) -> list[SavedPoint]:
    saved = goal.saved_paise - sum(amount for _, amount in contributions)
    points = [SavedPoint(day=started_on, saved_paise=saved)]
    for day, amount in contributions:
        saved += amount
        points.append(SavedPoint(day=max(day, started_on), saved_paise=saved))
    return points


async def _contributions(
    session: AsyncSession, user_id: UUID
) -> Mapping[UUID, list[tuple[date, int]]]:
    rows = await session.execute(
        select(
            GoalContribution.goal_id,
            GoalContribution.contributed_on,
            GoalContribution.amount_paise,
        )
        .where(GoalContribution.user_id == user_id)
        .order_by(GoalContribution.contributed_on, GoalContribution.created_at)
    )
    steps: dict[UUID, list[tuple[date, int]]] = defaultdict(list)
    for goal_id, day, amount in rows:
        steps[goal_id].append((day, amount))
    return steps


def _basis(finances: Finances, goal_id: UUID) -> PlanBasisResponse:
    flow, pace = finances.plan_input.flow, finances.pace
    return PlanBasisResponse(
        income_paise=flow.income_paise,
        autopays_paise=flow.autopays_paise,
        daily_spend_paise=pace.daily_paise,
        everyday_monthly_paise=round(pace.daily_paise * DAYS_PER_MONTH),
        big_purchases_monthly_paise=pace.big_purchases_monthly_paise,
        promised_trims_paise=0 if flow.is_assumed else flow.promised_trims_paise,
        saving_monthly_paise=flow.saving_paise,
        known_days=pace.known_days,
        estimated_days=pace.estimated_days,
        is_rough_guess=flow.is_assumed,
        starter_saving_percent=flow.starter_saving_percent,
        due_before_paise=total_due_before(finances.plan_input, goal_id),
    )


def _reject_past_date(target_date: date, today: date) -> None:
    if target_date <= today:
        raise InvalidInputError("Pick a date after today.", "target_date")
