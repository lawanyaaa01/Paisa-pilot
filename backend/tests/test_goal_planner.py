"""Can a goal be reached in time, and what each way forward really does."""

import random
from dataclasses import replace
from datetime import date, timedelta
from uuid import uuid4

import pytest

from app.models import Category
from app.services.goal_planner import (
    MoneyFlow,
    PlanChoice,
    PlanInput,
    PlannedEvent,
    PlannedGoal,
    Verdict,
    choose_trims,
    goal_delays,
    make_plan,
    preview_choice,
    preview_choices,
    round_down_nicely,
)
from app.services.spending_history import DAYS_PER_MONTH, CategoryPace

RUPEE = 100
TODAY = date(2026, 12, 18)


def goal(rupees, days, saved=0, name="Goa", **extra):
    return PlannedGoal(
        uuid4(), name, rupees * RUPEE, saved * RUPEE, TODAY + timedelta(days=days), **extra
    )


def plan_input(*goals, saving=10_000, events=(), **flow):
    values = {
        "income_paise": 30_000 * RUPEE,
        "autopays_paise": 5_000 * RUPEE,
        "spending_paise": (25_000 - saving) * RUPEE,
        "promised_trims_paise": 0,
        "is_assumed": False,
        "starter_saving_percent": 20,
    } | flow
    return PlanInput(TODAY, MoneyFlow(**values), goals, tuple(events), 5)


FOOD = CategoryPace(Category.FOOD, 9_000 * RUPEE, 3_000 * RUPEE, True)
SHOPPING = CategoryPace(Category.SHOPPING, 4_000 * RUPEE, 1_000 * RUPEE, True)


def test_a_goal_that_fits_exactly_is_reached_on_the_right_day():
    # ₹60,000 at ₹10,000 a month takes six average months.
    car = goal(60_000, 240)
    outlook = make_plan(plan_input(car)).outlook(car.id)
    assert outlook.expected_on == TODAY + timedelta(days=183)
    assert outlook.verdict is Verdict.ON_TRACK
    assert outlook.gap_monthly_paise == 0


@pytest.mark.parametrize(
    ("days", "verdict"),
    [(182, Verdict.SHORT), (183, Verdict.TIGHT), (191, Verdict.TIGHT), (192, Verdict.ON_TRACK)],
)
def test_the_verdict_changes_on_the_exact_day(days, verdict):
    car = goal(60_000, days)
    assert make_plan(plan_input(car)).outlook(car.id).verdict is verdict


def test_the_gap_is_exactly_what_is_missing():
    car = goal(60_000, 100)
    data = plan_input(car)
    gap = make_plan(data).outlook(car.id).gap_monthly_paise
    assert make_plan(data.with_extra_saving(gap)).outlook(car.id).verdict is Verdict.TIGHT
    assert make_plan(data.with_extra_saving(gap - 200)).outlook(car.id).verdict is Verdict.SHORT


def test_money_is_never_counted_twice_for_two_goals():
    trip, laptop = goal(30_000, 100, name="Trip"), goal(30_000, 185, name="Laptop")
    plan = make_plan(plan_input(trip, laptop))
    assert plan.outlook(trip.id).expected_on == TODAY + timedelta(days=92)
    assert plan.outlook(laptop.id).expected_on == TODAY + timedelta(days=183)
    alone = make_plan(plan_input(laptop)).outlook(laptop.id)
    assert alone.expected_on == TODAY + timedelta(days=92)


def test_one_impossible_goal_does_not_spoil_the_others():
    house, trip = goal(50_00_000, 90, name="House"), goal(20_000, 200, name="Trip")
    plan = make_plan(plan_input(house, trip))
    assert plan.outlook(trip.id).verdict is Verdict.ON_TRACK
    assert plan.outlook(house.id).verdict is Verdict.SHORT


def test_shares_never_add_up_to_more_than_is_saved():
    goals = [goal(20_000, days) for days in (40, 80, 120, 400)]
    plan = make_plan(plan_input(*goals))
    assert sum(outlook.share_paise for outlook in plan.outlooks) <= 10_000 * RUPEE


def test_a_coming_event_is_paid_for_first():
    trip = goal(30_000, 100)
    wedding = PlannedEvent(uuid4(), TODAY + timedelta(days=60), 5_000 * RUPEE)
    plan = make_plan(plan_input(trip, events=[wedding]))
    assert plan.outlook(trip.id).expected_on == TODAY + timedelta(days=107)


@pytest.mark.parametrize(
    ("changes", "verdict"),
    [
        ({"income_paise": None}, Verdict.NEEDS_INCOME),
        ({"spending_paise": 25_000 * RUPEE}, Verdict.NOTHING_TO_SAVE),
        ({"spending_paise": 40_000 * RUPEE}, Verdict.NOTHING_TO_SAVE),
    ],
)
def test_no_income_or_nothing_left_over(changes, verdict):
    trip = goal(30_000, 100)
    outlook = make_plan(plan_input(trip, **changes)).outlook(trip.id)
    assert (outlook.verdict, outlook.expected_on) == (verdict, None)


def test_reached_and_paused_goals_take_no_money():
    done, paused, live = goal(100, 50, saved=100), goal(9_000, 50, is_paused=True), goal(9_000, 50)
    plan = make_plan(plan_input(done, paused, live))
    assert plan.outlook(done.id).verdict is Verdict.REACHED
    assert plan.outlook(paused.id).verdict is Verdict.PAUSED
    assert plan.outlook(live.id).expected_on == TODAY + timedelta(days=28)


def test_a_rough_guess_is_used_until_spending_is_known():
    data = plan_input(goal(6_000, 60), is_assumed=True, spending_paise=0)
    assert data.flow.saving_paise == 6_000 * RUPEE
    heavy_bills = plan_input(is_assumed=True, autopays_paise=28_000 * RUPEE)
    assert heavy_bills.flow.saving_paise == 2_000 * RUPEE


def test_buying_something_today_moves_the_goal():
    trip = goal(30_000, 100)
    [delay] = goal_delays(plan_input(trip), 5_000 * RUPEE)
    assert (delay.after - delay.before).days == 15


def test_more_time_gives_a_month_end_that_works():
    car = goal(60_000, 60)
    choice = preview_choice(plan_input(car), car.id, PlanChoice.MORE_TIME, [], ())
    assert choice.goal.target_date == date(2027, 6, 30)
    assert choice.goal.target_paise == car.target_paise


def test_a_smaller_amount_keeps_the_date_and_fits():
    car = goal(60_000, 60)
    choice = preview_choice(plan_input(car), car.id, PlanChoice.SMALLER_AMOUNT, [], ())
    # Sixty days of saving is ₹19,712. With 5% spare that rounds down to ₹18,000.
    assert choice.goal.target_paise == 18_000 * RUPEE
    assert choice.goal.target_date == car.target_date


def test_changing_habits_can_keep_both_the_amount_and_the_date():
    car = goal(30_000, 80)
    choice = preview_choice(plan_input(car), car.id, PlanChoice.CHANGE_HABITS, [FOOD, SHOPPING], ())
    assert choice.keeps_date
    assert choice.goal == car
    food, shopping = choice.trims
    assert food.saving_paise == pytest.approx(3 * shopping.saving_paise, abs=3 * RUPEE)


def test_when_habits_are_not_enough_the_date_moves_and_says_so():
    car = goal(60_000, 60)
    choice = preview_choice(plan_input(car), car.id, PlanChoice.CHANGE_HABITS, [FOOD, SHOPPING], ())
    assert choice.is_available
    assert not choice.keeps_date
    assert choice.trimmed_monthly_paise == 4_000 * RUPEE
    waiting = preview_choice(plan_input(car), car.id, PlanChoice.MORE_TIME, [], ())
    assert car.target_date < choice.goal.target_date < waiting.goal.target_date


def test_protected_categories_are_left_alone():
    trims = choose_trims([FOOD, SHOPPING], {Category.FOOD}, 5_000 * RUPEE)
    assert [trim.category for trim in trims] == [Category.SHOPPING]
    assert choose_trims([FOOD], {Category.FOOD}, 5_000 * RUPEE) == ()


@pytest.mark.parametrize(
    ("rupees", "rounded"), [(3_42_150, 3_40_000), (18_773, 18_000), (47, 47), (0, 0), (-5, 0)]
)
def test_amounts_are_rounded_down_to_something_you_would_say(rupees, rounded):
    assert round_down_nicely(rupees * RUPEE) == rounded * RUPEE


def test_every_available_choice_really_solves_the_goal():
    """Random lives: whatever is offered must work once it is applied, and harm nothing."""
    chance = random.Random(7)
    offered = 0
    for _ in range(600):
        goals = [
            goal(chance.randint(1, 400) * 500, chance.randint(5, 1_500), name=str(index))
            for index in range(chance.randint(1, 4))
        ]
        events = [
            PlannedEvent(uuid4(), TODAY + timedelta(days=chance.randint(0, 300)), 3_000 * RUPEE)
            for _ in range(chance.randint(0, 2))
        ]
        data = plan_input(*goals, saving=chance.randint(-3_000, 12_000), events=events)
        plan = make_plan(data)
        assert len(plan.outlooks) == len(goals)
        for outlook in plan.outlooks:
            if outlook.verdict not in (Verdict.SHORT, Verdict.NOTHING_TO_SAVE):
                continue
            for choice in preview_choices(data, outlook.goal.id, [FOOD, SHOPPING], ()):
                if not choice.is_available:
                    continue
                offered += 1
                applied = data.with_goal(choice.goal).with_extra_saving(
                    choice.trimmed_monthly_paise
                )
                result = make_plan(applied).outlook(outlook.goal.id)
                assert result.verdict in (Verdict.ON_TRACK, Verdict.TIGHT), choice.choice
    assert offered > 500


def test_saving_day_by_day_reaches_every_goal_that_is_called_on_track():
    """Check the formula against a plain simulation that pays the earliest date first."""
    chance = random.Random(11)
    for _ in range(300):
        goals = [
            goal(chance.randint(1, 60) * 500, chance.randint(20, 700))
            for _ in range(chance.randint(1, 4))
        ]
        data = plan_input(*goals, saving=chance.randint(500, 12_000))
        on_track = {
            outlook.goal.id
            for outlook in make_plan(data).outlooks
            if outlook.verdict in (Verdict.ON_TRACK, Verdict.TIGHT)
        }
        waiting = sorted(
            (item for item in goals if item.id in on_track), key=lambda item: item.target_date
        )
        daily = data.flow.saving_paise / DAYS_PER_MONTH
        saved, day = 0.0, 0
        for item in waiting:
            while saved < item.remaining_paise - 1:
                saved += daily
                day += 1
            saved -= item.remaining_paise
            assert TODAY + timedelta(days=day) <= item.target_date


def test_a_promise_is_dropped_while_spending_is_only_guessed():
    flow = replace(plan_input().flow, is_assumed=True, promised_trims_paise=9_999)
    assert flow.saving_paise == flow.current_saving_paise
