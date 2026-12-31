"""What counts as a normal day, a habit and a lighter week."""

from datetime import date, timedelta

import pytest

from app.models import Category
from app.services.budget_engine import SpentItem
from app.services.spending_history import (
    DayKind,
    big_purchase_threshold,
    fill_days,
    history_start,
    measure_pace,
    normalise_label,
    usual_amounts,
)

RUPEE = 100
TODAY = date(2026, 12, 18)


def spent(rupees, days_ago, category=Category.FOOD, label=None, event_id=None):
    day = TODAY - timedelta(days=days_ago)
    return SpentItem(rupees * RUPEE, category, day, event_id, label)


def days_from(expenses, days, no_spend=(), average_days=7, big=10**9):
    start = TODAY - timedelta(days=days)
    empty = {TODAY - timedelta(days=ago) for ago in no_spend}
    return fill_days(expenses, empty, start, TODAY, average_days, big)


def test_a_blank_day_becomes_the_average_of_the_known_days_before_it():
    days = days_from([spent(100, 4), spent(300, 3)], 4)
    assert [day.kind for day in days] == ["logged", "logged", "estimated", "estimated", "open"]
    # The second blank day repeats the same average. It never averages an average.
    assert [day.total_paise for day in days] == [10_000, 30_000, 20_000, 20_000, 0]


def test_the_average_looks_only_at_the_last_few_known_days():
    days = days_from([spent(1_000, 4), spent(100, 3), spent(200, 2)], 4, average_days=2)
    assert days[-2].total_paise == 150 * RUPEE


def test_saying_nothing_was_spent_is_not_the_same_as_leaving_it_blank():
    days = days_from([spent(100, 3)], 3, no_spend=[2])
    assert [day.kind for day in days][1:3] == [DayKind.NO_SPEND, DayKind.ESTIMATED]
    assert days[2].total_paise == 50 * RUPEE


def test_blank_days_before_anything_is_known_are_not_guessed():
    days = days_from([spent(100, 1)], 3)
    assert [day.kind for day in days] == ["unknown", "unknown", "logged", "open"]
    pace = measure_pace([spent(100, 1)], days, 10**9, 20, 50)
    assert (pace.daily_paise, pace.known_days, pace.estimated_days) == (10_000, 1, 0)


def test_filling_a_day_in_replaces_its_estimate():
    before = days_from([spent(100, 2)], 2)
    after = days_from([spent(100, 2), spent(40, 1)], 2)
    assert before[1].total_paise == 100 * RUPEE
    assert (after[1].kind, after[1].total_paise) == ("logged", 40 * RUPEE)


def test_history_reaches_back_past_joining_until_a_big_gap():
    logged = {TODAY - timedelta(days=ago) for ago in (2, 4, 7, 20)}
    assert history_start(logged, TODAY, TODAY, 60) == TODAY - timedelta(days=7)
    assert history_start(set(), date(2026, 1, 1), TODAY, 60) == TODAY - timedelta(days=60)


def test_rent_does_not_make_every_day_look_expensive():
    expenses = [spent(100 + ago, ago) for ago in range(1, 31)]
    expenses.append(spent(8_000, 10, Category.BILLS))
    limit = big_purchase_threshold(expenses, 30_000 * RUPEE, 5)
    days = days_from(expenses, 30, big=limit)
    pace = measure_pace(expenses, days, limit, 20, 50)
    assert pace.daily_paise == pytest.approx(115.5 * RUPEE, abs=RUPEE)
    # Thirty-one days is a little over a month, so slightly less than the full rent.
    assert pace.big_purchases_monthly_paise == pytest.approx(8_000 * RUPEE, rel=0.03)


def test_a_dinner_among_chais_is_still_an_everyday_expense():
    expenses = [spent(20, ago) for ago in range(1, 20)] + [spent(300, 5)]
    assert big_purchase_threshold(expenses, 30_000 * RUPEE, 5) > 300 * RUPEE


def test_monthly_categories_add_up_to_the_everyday_month():
    expenses = [spent(100, ago) for ago in range(1, 29)]
    expenses += [spent(50, ago, Category.TRANSPORT) for ago in range(1, 29)]
    pace = measure_pace(expenses, days_from(expenses, 28), 10**9, 20, 50)
    assert sum(item.monthly_paise for item in pace.categories) == pytest.approx(
        pace.monthly_paise, abs=2
    )


def test_room_to_cut_comes_from_the_persons_own_lighter_weeks():
    # Four weeks of food: ₹700, ₹700, ₹1,400, ₹1,400. Steady transport never has room.
    expenses = [spent(100 if ago <= 14 else 200, ago) for ago in range(1, 29)]
    expenses += [spent(50, ago, Category.TRANSPORT) for ago in range(1, 29)]
    pace = measure_pace(expenses, days_from(expenses, 28), 10**9, 20, 50)
    food, transport = pace.categories
    # The mean week is ₹1,050 and the lowest quarter ₹700, so ₹350 a week, ₹50 a day.
    assert food.room_paise == pytest.approx(50 * 30.4375 * RUPEE, abs=5)
    assert food.is_room_from_own_weeks
    assert transport.room_paise == 0


def test_nobody_is_told_to_give_something_up_completely():
    expenses = [spent(1_500, ago, Category.SHOPPING) for ago in (3, 10)]
    expenses += [spent(50, ago) for ago in range(1, 29)]
    pace = measure_pace(expenses, days_from(expenses, 28), 10**9, 20, 50)
    shopping = next(item for item in pace.categories if item.category is Category.SHOPPING)
    assert shopping.room_paise == shopping.monthly_paise // 2


def test_with_little_history_the_room_is_a_gentle_share():
    expenses = [spent(100, ago) for ago in range(1, 5)]
    [food] = measure_pace(expenses, days_from(expenses, 4), 10**9, 20, 50).categories
    assert food.room_paise == food.monthly_paise // 5
    assert not food.is_room_from_own_weeks


def test_habits_are_found_even_when_they_are_written_differently():
    expenses = [
        spent(20, 1, label="Chai"),
        spent(25, 2, label="chai x2"),
        spent(20, 3, label=" CHAI "),
        spent(15, 4, label="chai!"),
        spent(500, 5, label="Shoes"),
        spent(40, 6, label="Bus"),
        spent(60, 7, label="Books"),
    ]
    [habit] = measure_pace(expenses, days_from(expenses, 7), 10**9, 20, 50).habits
    assert (habit.label, habit.average_paise) == ("Chai", 2_000)
    # Four in seven days is about seventeen a month.
    assert habit.times_per_month == 17.4
    assert normalise_label("चहा 2") == "चहा"
    assert usual_amounts(expenses) == {"chai": 2_000}


def test_blank_days_do_not_make_a_habit_look_rarer():
    full = [spent(20, ago, label="Chai") for ago in range(1, 21)]
    half = [spent(20, ago, label="Chai") for ago in range(1, 21, 2)]
    for expenses in (full, half):
        [habit] = measure_pace(expenses, days_from(expenses, 20), 10**9, 20, 50).habits
        assert habit.monthly_paise == pytest.approx(20 * 30.4375 * RUPEE, abs=1)


def test_no_history_at_all_is_simply_zero():
    pace = measure_pace([], days_from([], 0), 1, 20, 50)
    assert (pace.daily_paise, pace.monthly_paise, pace.categories, pace.habits) == (0, 0, (), ())
