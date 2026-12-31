"""The robot's board: adding ideas, settling them, and answering them."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import ConflictError
from app.models import (
    AiTaskKind,
    Suggestion,
    SuggestionKind,
    SuggestionStatus,
    User,
    Writer,
)
from app.schemas import SuggestionResponse, TrialResponse, WinResponse
from app.services.ai_queue import AiQueue
from app.services.finance_service import Finances
from app.services.records import get_owned
from app.services.suggestion_ideas import Subject, find_ideas
from app.services.suggestion_progress import TRIMS, Trial, read_trial, settled_status

RECENT_WINS = 3
OPEN_STATUSES = (SuggestionStatus.IDEA, SuggestionStatus.ACCEPTED)


async def refresh_board(session: AsyncSession, queue: AiQueue, finances: Finances) -> bool:
    """Settle finished ideas and, when it is time, add new ones. True when anything changed.

    Running it again changes nothing, so it is safe to call whenever the dashboard is opened.
    """
    has_settled = await _settle(session, finances)
    has_added = await _add_ideas(session, queue, finances)
    return has_settled or has_added


async def _settle(session: AsyncSession, finances: Finances) -> bool:
    autopays = {autopay.id: autopay for autopay in finances.autopays}
    goals = {goal.id: goal for goal in finances.goals}
    has_changed = False
    for suggestion in finances.suggestions:
        status = settled_status(
            suggestion,
            _trial(finances, suggestion),
            finances.pace,
            finances.days,
            autopays,
            goals,
            finances.today,
            finances.settings.days_to_learn_pace,
        )
        if status is not None:
            suggestion.status = status
            suggestion.settled_on = finances.today
            has_changed = True
    if has_changed:
        await session.commit()
    return has_changed


async def _add_ideas(session: AsyncSession, queue: AiQueue, finances: Finances) -> bool:
    user, settings, today = finances.user, finances.settings, finances.today
    open_ideas = [item for item in finances.suggestions if item.status in OPEN_STATUSES]
    is_due = user.last_coached_on is None or (
        today - user.last_coached_on
        >= timedelta(days=settings.coach_every_days if open_ideas else 1)
    )
    room = settings.max_open_ideas - sum(
        1 for item in open_ideas if item.status is SuggestionStatus.IDEA
    )
    if not is_due or room <= 0:
        return False

    ideas = find_ideas(finances, await _subjects_to_skip(session, finances))[:room]
    if not ideas:
        return False
    # Only the request that moves this date adds ideas, so two open tabs never add them twice.
    is_mine = await session.scalar(
        update(User)
        .where(
            User.id == user.id,
            User.last_coached_on.is_not_distinct_from(user.last_coached_on),
        )
        .values(last_coached_on=today)
        .returning(User.id)
        .execution_options(synchronize_session=False)
    )
    if is_mine is None:
        await session.rollback()
        return False
    session.add_all(
        Suggestion(
            user_id=user.id,
            goal_id=idea.goal_id,
            kind=idea.kind,
            status=SuggestionStatus.IDEA,
            subject=idea.subject,
            title=idea.title[: Suggestion.title.type.length],
            reason=idea.reason[: Suggestion.reason.type.length],
            steps=list(idea.steps),
            written_by=Writer.TEMPLATE,
            category=idea.category,
            baseline_paise=idea.baseline_paise,
            target_paise=idea.target_paise,
            days_sooner=idea.days_sooner,
        )
        for idea in ideas
    )
    await session.commit()
    await queue.add_once(session, user.id, AiTaskKind.COACH, {})
    return True


async def _subjects_to_skip(session: AsyncSession, finances: Finances) -> set[Subject]:
    rested_since = finances.today - timedelta(days=finances.settings.idea_rest_days)
    rows = await session.execute(
        select(Suggestion.kind, Suggestion.subject).where(
            Suggestion.user_id == finances.user.id,
            or_(
                Suggestion.status.in_(OPEN_STATUSES),
                # Feeding the gullak and filling days are worth doing again and again.
                (Suggestion.settled_on > rested_since)
                & Suggestion.kind.in_((*TRIMS, SuggestionKind.REVIEW_AUTOPAY)),
                (Suggestion.settled_on == finances.today),
            ),
        )
    )
    return {(kind, subject) for kind, subject in rows}


def describe_board(finances: Finances) -> list[SuggestionResponse]:
    """Promises in progress first, then the ideas that would help most."""
    ordered = sorted(
        finances.suggestions,
        key=lambda item: (item.status is not SuggestionStatus.ACCEPTED, -item.days_sooner),
    )
    return [_describe(finances, item) for item in ordered if item.status in OPEN_STATUSES]


async def recent_wins(session: AsyncSession, finances: Finances) -> list[WinResponse]:
    settled = await session.scalars(
        select(Suggestion)
        .where(
            Suggestion.user_id == finances.user.id,
            Suggestion.status.in_((SuggestionStatus.DONE, SuggestionStatus.MISSED)),
            Suggestion.settled_on
            > finances.today - timedelta(days=finances.settings.idea_rest_days),
        )
        .order_by(Suggestion.settled_on.desc(), Suggestion.created_at.desc())
        .limit(RECENT_WINS)
    )
    return [
        WinResponse(title=item.title, status=item.status, settled_on=item.settled_on)
        for item in settled
        if item.settled_on is not None
    ]


async def answer(
    session: AsyncSession,
    user: User,
    suggestion_id: UUID,
    status: SuggestionStatus,
    finances: Finances,
) -> SuggestionResponse:
    suggestion = await get_owned(session, Suggestion, suggestion_id, user.id)
    if suggestion.status not in OPEN_STATUSES:
        raise ConflictError("This idea is already settled.")
    suggestion.status = status
    suggestion.seen_at = suggestion.seen_at or datetime.now(UTC)
    if status is SuggestionStatus.ACCEPTED:
        suggestion.accepted_on = finances.today
    else:
        suggestion.settled_on = finances.today
    await session.commit()
    return _describe(finances, suggestion)


async def mark_seen(session: AsyncSession, user_id: UUID) -> None:
    await session.execute(
        update(Suggestion)
        .where(Suggestion.user_id == user_id, Suggestion.seen_at.is_(None))
        .values(seen_at=datetime.now(UTC))
    )
    await session.commit()


def _trial(finances: Finances, suggestion: Suggestion) -> Trial | None:
    return read_trial(
        suggestion,
        finances.expenses,
        finances.days,
        finances.big_purchase_from,
        finances.today,
        finances.settings.suggestion_trial_days,
    )


def _describe(finances: Finances, suggestion: Suggestion) -> SuggestionResponse:
    trial = _trial(finances, suggestion)
    is_trim = suggestion.kind in (*TRIMS, SuggestionKind.REVIEW_AUTOPAY)
    return SuggestionResponse(
        id=suggestion.id,
        goal_id=suggestion.goal_id,
        kind=suggestion.kind,
        status=suggestion.status,
        subject=suggestion.subject,
        title=suggestion.title,
        reason=suggestion.reason,
        steps=suggestion.steps,
        category=suggestion.category,
        monthly_saving_paise=(
            max(0, suggestion.baseline_paise - suggestion.target_paise) if is_trim else 0
        ),
        amount_paise=(
            suggestion.target_paise if suggestion.kind is SuggestionKind.FEED_GULLAK else 0
        ),
        days_sooner=suggestion.days_sooner,
        is_new=suggestion.seen_at is None,
        written_by=suggestion.written_by,
        trial=TrialResponse.model_validate(trial) if trial else None,
    )
