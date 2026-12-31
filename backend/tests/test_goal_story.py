"""The plain wording of each choice, which people read before Gemini has said anything."""

from datetime import date

from app.services.goal_planner import DateChange
from app.services.goal_story import _later_goals, _length_of, _sooner_goals

CHANGES = (
    DateChange("Goa trip", date(2027, 2, 15), date(2027, 2, 7)),
    DateChange("Laptop", date(2027, 5, 1), date(2027, 6, 1)),
    DateChange("House", None, date(2030, 1, 1)),
    DateChange("Bike", date(2027, 5, 1), None),
)


def test_other_goals_are_good_news_or_bad_news_but_never_both():
    assert _sooner_goals(CHANGES) == [
        "Goa trip also arrives 8 days sooner.",
        "House becomes possible by 1 January 2030.",
    ]
    assert _later_goals(CHANGES) == [
        "Laptop moves from 1 May 2027 to 1 June 2027.",
        "Bike would have to wait.",
    ]


def test_lengths_are_said_the_way_people_say_them():
    said = [_length_of(days) for days in (1, 59, 60, 365, 3_000)]
    assert said == ["1 day", "59 days", "about 2 months", "about 12 months", "about 8 years"]
