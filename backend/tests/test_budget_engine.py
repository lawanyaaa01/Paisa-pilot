"""The money maths. Pure functions, so these need no services running."""

from dataclasses import replace
from datetime import date, timedelta
from uuid import uuid4

import pytest

from app.models import AdjustmentTarget, Category, Frequency, RecoveryStrategy
from app.services.budget_engine import (
    Adjustment,
    AutopayItem,
    EventItem,
    GoalItem,
    Overspend,
    Snapshot,
    SpentItem,
    calculate,
)
from app.services.budget_health import Verdict, current_streak, health_score, simulate_purchase
from app.services.pay_cycle import (
    add_months,
    cycle_containing,
    next_payment_date,
    payment_dates_between,
)
from app.services.recovery_engine import _split_within_room, build_option, build_options

RUPEE = 100


def make_snapshot(**changes: object) -> Snapshot:
    snapshot = Snapshot(
        today=date(2026, 12, 18),
        payday=1,
        monthly_income_paise=31_000 * RUPEE,
        tracking_started_on=date(2026, 10, 1),
    )
    return replace(snapshot, **changes)


def spent(rupees: int, day: date, category: Category = Category.FOOD, **extra: object) -> SpentItem:
    return SpentItem(rupees * RUPEE, category, day, **extra)


@pytest.mark.parametrize(
    ("today", "payday", "start", "end"),
    [
        (date(2027, 2, 15), 31, date(2027, 1, 31), date(2027, 2, 27)),
        (date(2027, 2, 28), 31, date(2027, 2, 28), date(2027, 3, 30)),
        (date(2028, 2, 29), 30, date(2028, 2, 29), date(2028, 3, 29)),
        (date(2027, 4, 30), 31, date(2027, 4, 30), date(2027, 5, 30)),
        (date(2026, 12, 31), 1, date(2026, 12, 1), date(2026, 12, 31)),
        (date(2027, 1, 1), 5, date(2026, 12, 5), date(2027, 1, 4)),
    ],
)
def test_cycles_fit_months_of_every_length(today, payday, start, end):
    cycle = cycle_containing(today, payday)
    assert (cycle.start, cycle.end) == (start, end)


@pytest.mark.parametrize("payday", [1, 15, 28, 29, 30, 31])
def test_cycles_never_overlap_or_leave_a_gap(payday):
    day = date(2026, 1, 1)
    previous = cycle_containing(day, payday)
    while day < date(2029, 1, 1):
        current = cycle_containing(day, payday)
        assert current.start <= day <= current.end
        assert current == previous or current.start == previous.end + timedelta(days=1)
        previous = current
        day += timedelta(days=1)


def test_a_payment_due_on_the_31st_returns_to_the_31st_after_february():
    dates = payment_dates_between(
        date(2027, 1, 31), Frequency.MONTHLY, date(2027, 1, 1), date(2027, 3, 31)
    )
    assert dates == [date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31)]
    assert add_months(date(2028, 2, 29), 12) == date(2029, 2, 28)
    assert next_payment_date(date(2026, 1, 5), Frequency.QUARTERLY, date(2026, 12, 18)) == date(
        2027, 1, 5
    )


def test_safe_today_shares_what_is_left_over_the_remaining_days():
    status = calculate(make_snapshot(expenses=(spent(3_000, date(2026, 12, 5)),)))
    assert status.days_left == 14
    assert status.left_paise == 28_000 * RUPEE
    assert status.safe_today_paise == 2_000 * RUPEE
    # Friday to Sunday
    assert status.safe_this_week_paise == 6_000 * RUPEE


def test_spending_today_uses_up_todays_limit_but_not_tomorrows():
    status = calculate(
        make_snapshot(expenses=(spent(3_000, date(2026, 12, 5)), spent(500, date(2026, 12, 18))))
    )
    assert status.daily_allowance_paise == 2_000 * RUPEE
    assert status.safe_today_paise == 1_500 * RUPEE


def test_bills_goals_and_events_are_set_aside_before_anything_is_safe_to_spend():
    goal = GoalItem(uuid4(), "Laptop", 60_000 * RUPEE, 0, 5_000 * RUPEE)
    rent = AutopayItem(uuid4(), "Rent", 8_000 * RUPEE, Frequency.MONTHLY, date(2026, 10, 3))
    trip = EventItem(uuid4(), "Trip", date(2026, 12, 31), 3_100 * RUPEE, date(2026, 12, 1))
    status = calculate(make_snapshot(goals=(goal,), autopays=(rent,), events=(trip,)))
    assert status.pool_paise == (31_000 - 8_000 - 5_000 - 3_100) * RUPEE


def test_event_savings_across_months_add_up_to_exactly_the_cost():
    trip = EventItem(uuid4(), "Goa", date(2027, 2, 13), 7_777_77, date(2026, 12, 10))
    set_aside = [
        calculate(make_snapshot(today=day, events=(trip,))).events_paise
        for day in (date(2026, 12, 15), date(2027, 1, 15), date(2027, 2, 15), date(2027, 3, 15))
    ]
    assert sum(set_aside) == 7_777_77
    assert set_aside[-1] == 0


def test_event_spending_is_counted_once_and_only_the_excess_hurts():
    trip = EventItem(uuid4(), "Fest", date(2026, 12, 20), 2_000 * RUPEE, date(2026, 12, 1))
    within = make_snapshot(
        events=(trip,), expenses=(spent(1_500, date(2026, 12, 18), event_id=trip.id),)
    )
    beyond = make_snapshot(
        events=(trip,), expenses=(spent(2_600, date(2026, 12, 18), event_id=trip.id),)
    )
    assert calculate(within).pool_paise == 29_000 * RUPEE
    assert calculate(within).spent_paise == 0
    assert calculate(beyond).pool_paise == 28_400 * RUPEE


def test_joining_mid_month_starts_from_the_money_that_is_left():
    status = calculate(
        make_snapshot(tracking_started_on=date(2026, 12, 18), opening_balance_paise=1_400 * RUPEE)
    )
    assert status.pool_paise == 1_400 * RUPEE
    assert status.safe_today_paise == 100 * RUPEE

    next_month = calculate(
        make_snapshot(
            today=date(2027, 1, 1),
            tracking_started_on=date(2026, 12, 18),
            opening_balance_paise=1_400 * RUPEE,
        )
    )
    assert next_month.pool_paise == 31_000 * RUPEE


def test_joining_mid_month_without_a_balance_counts_only_the_days_that_are_left():
    status = calculate(make_snapshot(tracking_started_on=date(2026, 12, 18)))
    assert status.income_paise == 14_000 * RUPEE


def test_goals_get_a_smaller_share_in_the_month_someone_joins():
    goal = GoalItem(uuid4(), "Laptop", 60_000 * RUPEE, 0, 6_200 * RUPEE)
    status = calculate(
        make_snapshot(
            today=date(2026, 12, 30), tracking_started_on=date(2026, 12, 30), goals=(goal,)
        )
    )
    assert (status.income_paise, status.goals_paise) == (2_000 * RUPEE, 400 * RUPEE)


def test_a_blank_day_counts_as_its_average():
    blank = {date(2026, 12, 17): 700 * RUPEE}
    status = calculate(make_snapshot(estimated_days=blank))
    assert status.left_paise == 30_300 * RUPEE
    assert status.forecast.daily_average_paise == 50 * RUPEE


def test_cancelling_an_autopay_frees_future_payments_but_not_past_ones():
    gym = AutopayItem(uuid4(), "Gym", 500 * RUPEE, Frequency.WEEKLY, date(2026, 12, 3))
    assert calculate(make_snapshot(autopays=(gym,))).autopays_paise == 2_500 * RUPEE
    cancelled = replace(gym, cancelled_on=date(2026, 12, 18))
    assert calculate(make_snapshot(autopays=(cancelled,))).autopays_paise == 1_500 * RUPEE


def test_survival_mode_pauses_goals():
    goal = GoalItem(uuid4(), "Laptop", 60_000 * RUPEE, 0, 5_000 * RUPEE)
    normal = calculate(make_snapshot(goals=(goal,)))
    survival = calculate(make_snapshot(goals=(goal,), is_survival_mode=True))
    assert survival.left_paise - normal.left_paise == 5_000 * RUPEE


def test_forecast_says_when_money_runs_out():
    # ₹14,000 in the last 14 days is ₹1,000 a day, with ₹3,000 left after today.
    status = calculate(
        make_snapshot(
            monthly_income_paise=17_000 * RUPEE, expenses=(spent(14_000, date(2026, 12, 10)),)
        )
    )
    assert status.forecast.daily_average_paise == 1_000 * RUPEE
    assert status.forecast.runs_out_on == date(2026, 12, 22)
    assert status.forecast.projected_left_paise == -10_000 * RUPEE


@pytest.fixture
def overspent() -> Snapshot:
    """₹800 over the entertainment limit, with room to fix it in every possible way."""
    return make_snapshot(
        limits={
            Category.ENTERTAINMENT: 1_000 * RUPEE,
            Category.FOOD: 4_000 * RUPEE,
            Category.TRANSPORT: 2_000 * RUPEE,
        },
        expenses=(
            spent(1_800, date(2026, 12, 18), Category.ENTERTAINMENT),
            spent(3_000, date(2026, 12, 5)),
        ),
        goals=(GoalItem(uuid4(), "Laptop", 60_000 * RUPEE, 10_000 * RUPEE, 5_000 * RUPEE),),
        events=(EventItem(uuid4(), "Goa", date(2027, 1, 20), 8_000 * RUPEE, date(2026, 12, 1)),),
    )


def test_every_strategy_clears_the_overspend(overspent):
    [overspend] = calculate(overspent).overspends
    assert overspend == Overspend(Category.ENTERTAINMENT, 800 * RUPEE)
    for option in build_options(overspent, overspend):
        assert option.is_available, option.strategy
        assert option.after is not None
        assert option.after.overspends == ()


def test_absorb_moves_limits_without_creating_money(overspent):
    [overspend] = calculate(overspent).overspends
    option = build_option(overspent, overspend, RecoveryStrategy.ABSORB)
    assert sum(adjustment.amount_paise for adjustment in option.adjustments) == 0
    assert option.after is not None
    assert option.after.pool_paise == calculate(overspent).pool_paise


@pytest.mark.parametrize(
    ("total", "room"),
    [(800_00, [4_920_00, 1_880_00]), (999_99, [500_00, 499_99]), (1, [1, 1]), (301, [150, 151, 7])],
)
def test_split_adds_up_and_never_takes_more_than_there_is(total, room):
    shares = _split_within_room(total, room)
    assert sum(shares) == total
    assert all(0 <= share <= available for share, available in zip(shares, room, strict=True))


@pytest.mark.parametrize("strategy", [RecoveryStrategy.BORROW, RecoveryStrategy.SPREAD])
def test_money_taken_from_later_months_is_paid_back_in_full(overspent, strategy):
    [overspend] = calculate(overspent).overspends
    option = build_option(overspent, overspend, strategy)
    pool_changes = [
        adjustment
        for adjustment in option.adjustments
        if adjustment.target is AdjustmentTarget.POOL
    ]
    assert sum(adjustment.amount_paise for adjustment in pool_changes) == 0

    january = replace(overspent.with_adjustments(option.adjustments), today=date(2027, 1, 10))
    untouched = replace(overspent, today=date(2027, 1, 10))
    months = 1 if strategy is RecoveryStrategy.BORROW else 3
    difference = calculate(untouched).pool_paise - calculate(january).pool_paise
    assert difference == pytest.approx(800 * RUPEE / months, abs=RUPEE)


def test_delaying_a_goal_saves_less_for_it_this_month(overspent):
    [overspend] = calculate(overspent).overspends
    option = build_option(overspent, overspend, RecoveryStrategy.DELAY_GOAL)
    assert option.after is not None
    assert calculate(overspent).goals_paise - option.after.goals_paise == 800 * RUPEE


def test_strategies_explain_why_they_cannot_help():
    snapshot = make_snapshot(
        limits={Category.FOOD: 1_000 * RUPEE}, expenses=(spent(1_500, date(2026, 12, 18)),)
    )
    [overspend] = calculate(snapshot).overspends
    options = {option.strategy: option for option in build_options(snapshot, overspend)}
    for strategy in (
        RecoveryStrategy.ABSORB,
        RecoveryStrategy.DELAY_GOAL,
        RecoveryStrategy.TRIM_EVENT,
    ):
        assert not options[strategy].is_available
        assert options[strategy].unavailable_reason


def test_adjustments_from_another_month_are_ignored():
    adjustment = Adjustment(date(2026, 11, 1), AdjustmentTarget.POOL, "", 5_000, "old")
    assert calculate(make_snapshot(adjustments=(adjustment,))).adjustments_paise == 0


@pytest.mark.parametrize(
    ("rupees", "verdict"),
    [
        (2_214, Verdict.COMFORTABLE),
        (2_215, Verdict.TIGHT),
        (31_000, Verdict.TIGHT),
        (31_001, Verdict.NOT_AFFORDABLE),
    ],
)
def test_affordability_boundaries(rupees, verdict):
    # ₹31,000 over 14 days is ₹2,214.28 a day.
    result = simulate_purchase(make_snapshot(), rupees * RUPEE, Category.SHOPPING)
    assert result.verdict is verdict


def test_streak_survives_until_the_end_of_today():
    today = date(2026, 12, 18)
    days = {today - timedelta(days=offset) for offset in (1, 2, 3, 5)}
    assert current_streak(days, today) == 3
    assert current_streak(days | {today}, today) == 4
    assert current_streak(set(), today) == 0


def test_health_score_stays_between_0_and_100(overspent):
    broke = make_snapshot(expenses=(spent(90_000, date(2026, 12, 2)),))
    # On the last day the plan is to have nothing left, which once caused a division by zero.
    broke_on_the_last_day = replace(broke, today=date(2026, 12, 31))
    without_income = replace(broke, monthly_income_paise=0)
    for snapshot, streak in (
        (overspent, 0),
        (overspent, 30),
        (broke, 0),
        (broke_on_the_last_day, 0),
        (without_income, 0),
        (make_snapshot(), 9),
    ):
        assert 0 <= health_score(calculate(snapshot), streak).total <= 100
