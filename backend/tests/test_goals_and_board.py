"""The whole journey: no questions at the start, a goal, a way forward, and the robot's board."""

import asyncio
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import update

from app.clock import current_date
from app.config import get_settings
from app.db import session_factory
from app.main import app
from app.models import AiTask, AiTaskStatus
from app.services import reminder_service
from app.services.reminder_service import send_due_reminders
from tests.conftest import TODAY, answer_of, sign_up

RUPEE = 100


async def spend(client, days_ago, rupees, category="food", note="Swiggy"):
    day = (TODAY - timedelta(days=days_ago)).isoformat()
    body = {"amount_paise": rupees * RUPEE, "category": category, "note": note, "spent_on": day}
    assert (await client.post("/expenses", json=body)).status_code == 201


async def add_goal(client, name="Goa trip", rupees=60_000, day="2027-03-31"):
    body = {"name": name, "target_paise": rupees * RUPEE, "target_date": day}
    response = await client.post("/goals", json=body)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
async def spender(client):
    """Four weeks of food: two light, two heavy. ₹20,000 comes in and about ₹15,200 goes out."""
    for days_ago in range(1, 29):
        await spend(client, days_ago, 300 if days_ago <= 14 else 700)
    return client


async def test_a_new_person_is_asked_nothing_and_still_gets_a_dashboard(anonymous, gemini):
    anonymous.headers["Authorization"] = f"Bearer {await sign_up(anonymous)}"
    dashboard = (await anonymous.get("/dashboard")).json()
    assert dashboard["money"]["income_paise"] is None
    assert dashboard["robot"]["need"] == "income"
    assert dashboard["goals"] == []
    [today] = dashboard["days"]
    assert (today["day"], today["kind"]) == ("2026-12-18", "open")

    goal = await add_goal(anonymous)
    assert goal["verdict"] == "needs_income"
    await anonymous.patch("/users/me", json={"monthly_income_paise": 40_000 * RUPEE})
    dashboard = (await anonymous.get("/dashboard")).json()
    # Nothing is known yet, so a fifth of the income is assumed and said to be a guess.
    assert dashboard["money"]["saving_monthly_paise"] == 8_000 * RUPEE
    assert dashboard["money"]["is_rough_guess"] is True
    [idea] = dashboard["suggestions"]
    assert idea["title"] == "Show me 3 days of your life"

    for days_ago in (1, 2, 3):
        await spend(anonymous, days_ago, 200)
    dashboard = (await anonymous.get("/dashboard")).json()
    assert dashboard["money"]["is_rough_guess"] is False
    assert idea["title"] in [win["title"] for win in dashboard["recent_wins"]]


async def test_the_plan_uses_real_spending(spender):
    money = (await spender.get("/dashboard")).json()["money"]
    assert money["daily_spend_paise"] == 500 * RUPEE
    assert money["saving_monthly_paise"] == (
        money["income_paise"] - money["autopays_monthly_paise"] - money["spending_monthly_paise"]
    )


async def test_a_goal_that_does_not_fit_gets_three_explained_choices(spender):
    preview = await spender.post(
        "/goal-previews", json={"target_paise": 60_000 * RUPEE, "target_date": "2027-03-31"}
    )
    goal = await add_goal(spender)
    assert preview.json()["verdict"] == goal["verdict"] == "short"
    assert preview.json()["expected_on"] == goal["expected_on"]

    plan = (await spender.get(f"/goals/{goal['id']}/plan")).json()
    choices = {choice["choice"]: choice for choice in plan["choices"]}
    assert set(choices) == {"more_time", "smaller_amount", "change_habits"}
    assert choices["more_time"]["target_date"] > goal["target_date"]
    assert choices["smaller_amount"]["target_paise"] < goal["target_paise"]
    assert choices["change_habits"]["trims"][0]["category"] == "food"
    for choice in plan["choices"]:
        assert choice["is_available"]
        assert choice["story"]["gains"]
        assert choice["story"]["costs"]
        assert choice["story"]["daily_life"]

    dashboard = (await spender.get("/dashboard")).json()
    assert dashboard["robot"] == dashboard["robot"] | {"need": "plan", "goal_id": goal["id"]}


@pytest.mark.parametrize("choice", ["more_time", "smaller_amount", "change_habits"])
async def test_choosing_recalculates_everything_once(spender, choice):
    goal = await add_goal(spender)
    path = f"/goals/{goal['id']}/plan-choices"
    taps = await asyncio.gather(*(spender.post(path, json={"choice": choice}) for _ in range(3)))
    assert sorted(tap.status_code for tap in taps) == [201, 409, 409]
    plan = next(tap.json() for tap in taps if tap.status_code == 201)
    assert plan["goal"]["verdict"] in ("on_track", "tight")
    assert plan["choices"] == []

    board = (await spender.get("/dashboard")).json()["suggestions"]
    promises = [item for item in board if item["status"] == "accepted"]
    assert len(promises) == (1 if choice == "change_habits" else 0)


async def test_gemini_retells_the_choices_but_cannot_invent_numbers(spender, gemini):
    goal = await add_goal(spender)
    path = f"/goals/{goal['id']}"
    plan = (await spender.get(f"{path}/plan")).json()
    assert (plan["written_by"], plan["can_be_personalised"]) == ("template", True)
    story = {
        "headline": "Give yourself more time",
        "gains": ["The full ₹60,000 is still yours."],
        "costs": ["It will cost you ₹12,345 extra."],
        "daily_life": ["Swiggy nights can stay."],
    }
    gemini.answers.append({"more_time": story, "smaller_amount": story, "change_habits": story})
    assert (await spender.post(f"{path}/explanations")).status_code == 202
    for _ in range(100):
        told = (await spender.get(f"{path}/plan")).json()
        if told["written_by"] == "gemini":
            break
        await asyncio.sleep(0.02)
    first = told["choices"][0]["story"]
    assert first["headline"] == "Give yourself more time"
    assert first["costs"] == plan["choices"][0]["story"]["costs"]

    # New numbers make the old retelling out of date at once.
    await spend(spender, 0, 5_000)
    await spend(spender, 1, 900)
    assert (await spender.get(f"{path}/plan")).json()["written_by"] == "template"


async def test_ideas_stay_until_they_are_settled(spender):
    await add_goal(spender)
    board = (await spender.get("/dashboard")).json()["suggestions"]
    assert {idea["kind"] for idea in board} == {"feed_gullak", "trim_habit"}
    assert all(idea["is_new"] for idea in board)
    assert (await spender.post("/suggestion-views")).status_code == 204
    board = (await spender.get("/dashboard")).json()["suggestions"]
    assert not any(idea["is_new"] for idea in board)
    assert len(board) == 2

    habit = next(idea for idea in board if idea["kind"] == "trim_habit")
    assert habit["days_sooner"] > 0
    before = (await spender.get("/dashboard")).json()["money"]["saving_monthly_paise"]
    accepted = await spender.patch(f"/suggestions/{habit['id']}", json={"status": "accepted"})
    assert accepted.json()["trial"] | {} == {
        "day": 1,
        "total_days": 28,
        "known_days": 0,
        "spent_paise": 0,
        "allowed_paise": 0,
    }
    after = (await spender.get("/dashboard")).json()["money"]["saving_monthly_paise"]
    assert after - before == habit["monthly_saving_paise"]

    feed = next(idea for idea in board if idea["kind"] == "feed_gullak")
    goal_id = feed["goal_id"]
    await spender.post(
        f"/goals/{goal_id}/contributions", json={"amount_paise": feed["amount_paise"]}
    )
    dashboard = (await spender.get("/dashboard")).json()
    assert feed["title"] in [win["title"] for win in dashboard["recent_wins"]]
    assert feed["id"] not in [idea["id"] for idea in dashboard["suggestions"]]


async def test_a_kept_promise_becomes_a_win(spender):
    await add_goal(spender)
    board = (await spender.get("/dashboard")).json()["suggestions"]
    habit = next(idea for idea in board if idea["kind"] == "trim_habit")
    await spender.patch(f"/suggestions/{habit['id']}", json={"status": "accepted"})
    for days_later in range(28):
        day = (TODAY + timedelta(days=days_later)).isoformat()
        app.dependency_overrides[current_date] = lambda: TODAY + timedelta(days=40)
        assert (await spender.put(f"/no-spend-days/{day}")).status_code == 204
    app.dependency_overrides[current_date] = lambda: TODAY + timedelta(days=28)
    wins = (await spender.get("/dashboard")).json()["recent_wins"]
    assert {"title": habit["title"], "status": "done"}.items() <= wins[0].items()


async def test_two_open_tabs_never_double_the_ideas(spender):
    await add_goal(spender)
    await asyncio.gather(*(spender.get("/dashboard") for _ in range(4)))
    board = (await spender.get("/dashboard")).json()["suggestions"]
    assert len({(idea["kind"], idea["subject"]) for idea in board}) == len(board)


async def test_a_blank_day_is_estimated_until_it_is_filled_in(client):
    for days_ago, rupees in ((4, 100), (3, 300)):
        await spend(client, days_ago, rupees)
    days = {day["day"]: day for day in (await client.get("/dashboard")).json()["days"]}
    assert (days["2026-12-17"]["kind"], days["2026-12-17"]["total_paise"]) == ("estimated", 20_000)

    assert (await client.put("/no-spend-days/2026-12-17")).status_code == 204
    days = {day["day"]: day for day in (await client.get("/dashboard")).json()["days"]}
    assert (days["2026-12-17"]["kind"], days["2026-12-17"]["total_paise"]) == ("no_spend", 0)
    assert (await client.put("/no-spend-days/2026-12-19")).status_code == 422


async def test_a_goal_needs_a_future_date(client):
    body = {"name": "Car", "target_paise": 100, "target_date": TODAY.isoformat()}
    response = await client.post("/goals", json=body)
    assert (response.status_code, response.json()["field"]) == (422, "target_date")


async def test_a_task_left_behind_by_a_stopped_server_is_finished(client, gemini):
    release = asyncio.Event()
    started = asyncio.Event()

    async def stuck(*_, **__):
        started.set()
        await release.wait()
        raise RuntimeError("the old server never answers")

    original = gemini.generate
    gemini.generate = stuck
    task = (await client.post("/messages", json={"text": "chai 20"})).json()
    await started.wait()
    gemini.generate = original
    async with session_factory.begin() as session:
        long_ago = datetime.now().astimezone() - timedelta(hours=1)
        await session.execute(
            update(AiTask).where(AiTask.id == task["id"]).values(started_at=long_ago)
        )
    path = f"/ai-tasks/{task['id']}"
    for _ in range(100):
        status = (await client.get(path)).json()["status"]
        if status == AiTaskStatus.DONE:
            break
        await asyncio.sleep(0.02)
    assert status == "done"
    release.set()


async def test_people_cannot_see_each_others_robot(client, gemini):
    task = await answer_of(client, await client.post("/messages", json={"text": "chai 20"}))
    goal = await add_goal(client)
    client.headers["Authorization"] = f"Bearer {await sign_up(client)}"
    for path in (f"/ai-tasks/{task['id']}", f"/goals/{goal['id']}/plan"):
        assert (await client.get(path)).status_code == 404
    body = {"choice": "more_time"}
    assert (await client.post(f"/goals/{goal['id']}/plan-choices", json=body)).status_code == 404
    assert (await client.post(f"/goals/{goal['id']}/explanations")).status_code == 404


async def test_a_reminder_goes_out_once_and_only_when_the_day_is_blank(client, monkeypatch):
    sent = []
    monkeypatch.setattr(reminder_service, "webpush", lambda **request: sent.append(request["data"]))
    keys = SimpleNamespace(get_secret_value=lambda: "private")
    settings = get_settings().model_copy(
        update={"vapid_public_key": "public", "vapid_private_key": keys}
    )
    subscription = {
        "endpoint": f"https://push.example/{client.headers['Authorization'][-20:]}",
        "keys": {"p256dh": "key", "auth": "auth"},
    }
    assert (await client.post("/push-subscriptions", json=subscription)).status_code == 204

    async def run(day: date, hour: int) -> int:
        async with session_factory() as session:
            now = datetime(day.year, day.month, day.day, hour, 5, tzinfo=settings.zone)
            return await send_due_reminders(session, settings, now)

    assert await run(TODAY, 20) == 0
    assert await run(TODAY, 21) == 1
    assert await run(TODAY, 22) == 0
    assert "How was today, Asha?" in sent[0]
    app.dependency_overrides[current_date] = lambda: TODAY + timedelta(days=1)
    await client.put(f"/no-spend-days/{TODAY + timedelta(days=1)}")
    assert await run(TODAY + timedelta(days=1), 21) == 0


async def test_the_reminder_timer_needs_its_secret(anonymous):
    assert (await anonymous.post("/reminder-runs")).status_code == 401
    anonymous.headers["Authorization"] = "Bearer guess"
    assert (await anonymous.post("/reminder-runs")).status_code == 401
