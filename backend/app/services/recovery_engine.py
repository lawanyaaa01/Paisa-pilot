"""Turns an overspend into recovery options. Pure functions, like the budget engine."""

from collections.abc import Callable
from dataclasses import dataclass

from app.models import AdjustmentTarget, Category, RecoveryStrategy
from app.services.budget_engine import (
    Adjustment,
    BudgetStatus,
    Overspend,
    Snapshot,
    calculate,
)
from app.services.money import PAISE_PER_RUPEE, format_rupees
from app.services.pay_cycle import shift_cycle

SPREAD_CYCLES = 3


@dataclass(frozen=True, slots=True)
class RecoveryOption:
    strategy: RecoveryStrategy
    adjustments: tuple[Adjustment, ...]
    after: BudgetStatus | None
    unavailable_reason: str | None = None

    @property
    def is_available(self) -> bool:
        return self.unavailable_reason is None


class StrategyUnavailableError(Exception):
    """The strategy cannot cover this overspend. The message says why."""


def find_overspend(status: BudgetStatus, category: Category | None) -> Overspend | None:
    return next((item for item in status.overspends if item.category == category), None)


def build_options(snapshot: Snapshot, overspend: Overspend) -> list[RecoveryOption]:
    return [build_option(snapshot, overspend, strategy) for strategy in RecoveryStrategy]


def build_option(
    snapshot: Snapshot, overspend: Overspend, strategy: RecoveryStrategy
) -> RecoveryOption:
    try:
        adjustments = STRATEGIES[strategy](snapshot, overspend)
    except StrategyUnavailableError as error:
        return RecoveryOption(strategy, (), None, str(error))
    adjusted = snapshot.with_adjustments(adjustments)
    return RecoveryOption(strategy, tuple(adjustments), calculate(adjusted))


def _reason(overspend: Overspend) -> str:
    source = overspend.category.value.replace("_", " ") if overspend.category else "budget"
    return f"because of the {format_rupees(overspend.amount_paise)} {source} overspend"


def _raise_category_limit(
    snapshot: Snapshot, overspend: Overspend, explanation: str
) -> list[Adjustment]:
    if overspend.category is None:
        return []
    return [
        Adjustment(
            snapshot.cycle.start,
            AdjustmentTarget.CATEGORY,
            overspend.category.value,
            overspend.amount_paise,
            explanation,
        )
    ]


def _split_by_weight(total: int, weights: list[int], unit: int) -> list[int]:
    """Split in proportion to weights, in multiples of `unit`. The shares add up to `total`."""
    weight_sum = sum(weights)
    units, remainder = divmod(total, unit)
    shares = [units * weight // weight_sum * unit for weight in weights]
    for index in range(units - sum(shares) // unit):
        shares[index] += unit
    shares[0] += remainder
    return shares


def _split_within_room(total: int, room: list[int]) -> list[int]:
    """Prefer whole rupees, unless rounding would push a category past the room it has."""
    shares = _split_by_weight(total, room, PAISE_PER_RUPEE)
    if any(share > available for share, available in zip(shares, room, strict=True)):
        return _split_by_weight(total, room, 1)
    return shares


def _absorb(snapshot: Snapshot, overspend: Overspend) -> list[Adjustment]:
    if overspend.category is None:
        raise StrategyUnavailableError("Moving limits around does not add money to the month.")
    donors = [
        (status.category, status.left_paise)
        for status in calculate(snapshot).categories
        if status.left_paise is not None and status.left_paise > 0
    ]
    donors.sort(key=lambda donor: donor[1], reverse=True)
    if sum(room for _, room in donors) < overspend.amount_paise:
        raise StrategyUnavailableError("Your other categories do not have enough room left.")

    shares = _split_within_room(overspend.amount_paise, [room for _, room in donors])
    reductions = [
        Adjustment(
            snapshot.cycle.start,
            AdjustmentTarget.CATEGORY,
            category.value,
            -share,
            _reason(overspend),
        )
        for (category, _), share in zip(donors, shares, strict=True)
        if share
    ]
    return [
        *_raise_category_limit(snapshot, overspend, "covered by your other categories"),
        *reductions,
    ]


def _take_from_future_cycles(
    snapshot: Snapshot, overspend: Overspend, cycles: int, explanation: str
) -> list[Adjustment]:
    adjustments = [
        *_raise_category_limit(snapshot, overspend, explanation),
        Adjustment(
            snapshot.cycle.start,
            AdjustmentTarget.POOL,
            "",
            overspend.amount_paise,
            explanation,
        ),
    ]
    for offset, share in enumerate(
        _split_by_weight(overspend.amount_paise, [1] * cycles, PAISE_PER_RUPEE), 1
    ):
        if share:
            future = shift_cycle(snapshot.cycle, offset, snapshot.payday)
            adjustments.append(
                Adjustment(future.start, AdjustmentTarget.POOL, "", -share, _reason(overspend))
            )
    return adjustments


def _spread(snapshot: Snapshot, overspend: Overspend) -> list[Adjustment]:
    return _take_from_future_cycles(
        snapshot, overspend, SPREAD_CYCLES, f"spread over the next {SPREAD_CYCLES} months"
    )


def _borrow(snapshot: Snapshot, overspend: Overspend) -> list[Adjustment]:
    return _take_from_future_cycles(snapshot, overspend, 1, "borrowed from next month")


def _delay_goal(snapshot: Snapshot, overspend: Overspend) -> list[Adjustment]:
    needed = overspend.amount_paise
    reductions = []
    goals = sorted(
        calculate(snapshot).goals,
        key=lambda goal: goal.planned_this_cycle_paise - goal.contributed_this_cycle_paise,
        reverse=True,
    )
    for goal in goals:
        share = min(needed, goal.planned_this_cycle_paise - goal.contributed_this_cycle_paise)
        if share > 0:
            reductions.append(
                Adjustment(
                    snapshot.cycle.start,
                    AdjustmentTarget.GOAL,
                    str(goal.id),
                    -share,
                    _reason(overspend),
                )
            )
            needed -= share
    if needed > 0:
        raise StrategyUnavailableError("This month's goal savings are smaller than the overspend.")
    return [
        *_raise_category_limit(snapshot, overspend, "covered by saving less for goals"),
        *reductions,
    ]


def _trim_event(snapshot: Snapshot, overspend: Overspend) -> list[Adjustment]:
    upcoming = [event for event in calculate(snapshot).events if event.event_date >= snapshot.today]
    event = max(
        upcoming, key=lambda item: item.estimated_cost_paise - item.spent_paise, default=None
    )
    if event is None:
        raise StrategyUnavailableError("You have no upcoming event to trim.")
    if event.estimated_cost_paise - event.spent_paise < overspend.amount_paise:
        raise StrategyUnavailableError("Your upcoming events cost less than the overspend.")
    return [
        *_raise_category_limit(snapshot, overspend, f"covered by trimming {event.name}"),
        Adjustment(
            snapshot.cycle.start,
            AdjustmentTarget.EVENT,
            str(event.id),
            -overspend.amount_paise,
            _reason(overspend),
        ),
    ]


STRATEGIES: dict[RecoveryStrategy, Callable[[Snapshot, Overspend], list[Adjustment]]] = {
    RecoveryStrategy.ABSORB: _absorb,
    RecoveryStrategy.SPREAD: _spread,
    RecoveryStrategy.BORROW: _borrow,
    RecoveryStrategy.DELAY_GOAL: _delay_goal,
    RecoveryStrategy.TRIM_EVENT: _trim_event,
}
