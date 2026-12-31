"""Applies, lists and undoes recovery plans."""

from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import ConflictError
from app.models import BudgetAdjustment, Category, RecoveryPlan, RecoveryStrategy, User
from app.schemas import (
    AdjustmentResponse,
    OverspendResponse,
    RecoveryOptionResponse,
    RecoveryOptionsResponse,
    RecoveryPlanResponse,
    RecoveryPreviewResponse,
)
from app.services.budget_engine import Overspend, Snapshot, calculate
from app.services.finance_service import load_snapshot
from app.services.records import get_owned
from app.services.recovery_engine import build_option, build_options, find_overspend


def _require_overspend(snapshot: Snapshot, category: Category | None) -> Overspend:
    overspend = find_overspend(calculate(snapshot), category)
    if overspend is None:
        raise ConflictError("There is no overspend to recover from here.", "category")
    return overspend


async def preview_options(
    session: AsyncSession, user: User, category: Category | None, today: date
) -> RecoveryOptionsResponse:
    snapshot = await load_snapshot(session, user, today)
    overspend = _require_overspend(snapshot, category)
    return RecoveryOptionsResponse(
        overspend=OverspendResponse.model_validate(overspend),
        before=RecoveryPreviewResponse.model_validate(calculate(snapshot)),
        options=[
            RecoveryOptionResponse.model_validate(option)
            for option in build_options(snapshot, overspend)
        ],
    )


async def apply_plan(
    session: AsyncSession,
    user: User,
    strategy: RecoveryStrategy,
    category: Category | None,
    today: date,
) -> RecoveryPlanResponse:
    # Locking the user makes a double tap wait, then find no overspend left to recover.
    await session.execute(select(User.id).where(User.id == user.id).with_for_update())
    snapshot = await load_snapshot(session, user, today)
    overspend = _require_overspend(snapshot, category)
    option = build_option(snapshot, overspend, strategy)
    if option.unavailable_reason is not None:
        raise ConflictError(option.unavailable_reason, "strategy")

    plan = RecoveryPlan(
        user_id=user.id,
        strategy=strategy,
        category=category,
        overspend_paise=overspend.amount_paise,
        cycle_start=snapshot.cycle.start,
    )
    session.add(plan)
    await session.flush()
    rows = [
        BudgetAdjustment(
            user_id=user.id,
            recovery_plan_id=plan.id,
            cycle_start=adjustment.cycle_start,
            target=adjustment.target,
            target_key=adjustment.target_key,
            amount_paise=adjustment.amount_paise,
            reason=adjustment.reason,
        )
        for adjustment in option.adjustments
    ]
    session.add_all(rows)
    await session.commit()
    return _describe_plan(plan, rows)


async def list_plans(
    session: AsyncSession, user_id: UUID, limit: int
) -> list[RecoveryPlanResponse]:
    plans = (
        await session.scalars(
            select(RecoveryPlan)
            .where(RecoveryPlan.user_id == user_id)
            .order_by(RecoveryPlan.created_at.desc())
            .limit(limit)
        )
    ).all()
    adjustments = (
        await session.scalars(
            select(BudgetAdjustment).where(
                BudgetAdjustment.recovery_plan_id.in_([plan.id for plan in plans])
            )
        )
    ).all()
    return [
        _describe_plan(plan, [row for row in adjustments if row.recovery_plan_id == plan.id])
        for plan in plans
    ]


async def undo_plan(session: AsyncSession, user_id: UUID, plan_id: UUID) -> None:
    await session.delete(await get_owned(session, RecoveryPlan, plan_id, user_id))
    await session.commit()


def _describe_plan(plan: RecoveryPlan, adjustments: list[BudgetAdjustment]) -> RecoveryPlanResponse:
    return RecoveryPlanResponse(
        id=plan.id,
        strategy=plan.strategy,
        category=plan.category,
        overspend_paise=plan.overspend_paise,
        cycle_start=plan.cycle_start,
        created_at=plan.created_at,
        adjustments=[AdjustmentResponse.model_validate(row) for row in adjustments],
    )
