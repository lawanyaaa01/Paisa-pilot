"""The HTTP API end to end: accounts, money, permissions and failures."""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pymongo.errors import ServerSelectionTimeoutError
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.exc import OperationalError

from app.db import get_db
from app.main import app
from tests.conftest import answer_of, sign_up

RUPEE = 100
TODAY = "2026-12-18"


def expense(rupees: int = 100, category: str = "food", **extra):
    return {"amount_paise": rupees * RUPEE, "category": category, "spent_on": TODAY, **extra}


async def test_login_refresh_and_logout(anonymous):
    await sign_up(anonymous)
    old_cookie = anonymous.cookies["refresh_token"]
    refreshed = await anonymous.post("/auth/refresh")
    assert refreshed.status_code == 200
    assert anonymous.cookies["refresh_token"] != old_cookie

    assert (await anonymous.post("/auth/logout")).status_code == 204
    assert (await anonymous.post("/auth/refresh")).status_code == 401
    # The copy taken before logging out is dead too.
    stolen = await anonymous.post(
        "/auth/refresh", headers={"Cookie": f"refresh_token={old_cookie}"}
    )
    assert stolen.status_code == 401


async def test_the_refresh_cookie_is_hidden_from_scripts(anonymous):
    response = await anonymous.post(
        "/auth/register",
        json={
            "email": f"{uuid4().hex}@Example.com",
            "password": "correct-horse-battery",
            "display_name": "Asha",
        },
    )
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "refresh_token" not in response.json()


async def test_wrong_passwords_are_refused_then_limited(anonymous):
    body = {"email": f"{uuid4().hex}@example.com", "password": "wrong"}
    codes = [(await anonymous.post("/auth/login", json=body)).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10
    assert codes[10] == 429


@pytest.mark.parametrize("header", [None, "Bearer nonsense", "Basic abc"])
async def test_private_routes_need_a_valid_token(anonymous, header):
    response = await anonymous.get("/summary", headers={"Authorization": header} if header else {})
    assert response.status_code == 401
    assert response.json()["error"] == "not_authenticated"


async def test_errors_share_one_shape(client):
    invalid = await client.post("/expenses", json=expense(rupees=-5))
    assert invalid.status_code == 422
    assert invalid.json()["field"] == "amount_paise"
    assert set(invalid.json()) == {"error", "field", "message"}

    future = await client.post("/expenses", json=expense() | {"spent_on": "2026-12-19"})
    assert (future.status_code, future.json()["field"]) == (422, "spent_on")
    unknown_field = await client.post("/expenses", json=expense(colour="red"))
    assert unknown_field.status_code == 422
    assert (await client.get("/nowhere")).json()["error"] == "not_found"


async def test_sending_the_same_expense_twice_saves_it_once(client):
    body = expense(client_reference=str(uuid4()))
    responses = await asyncio.gather(*(client.post("/expenses", json=body) for _ in range(5)))
    assert {response.status_code for response in responses} == {201}
    assert len({response.json()["id"] for response in responses}) == 1
    assert (await client.get("/expenses")).json()["total"] == 1


async def test_a_batch_is_saved_completely_or_not_at_all(client):
    bad_batch = {"expenses": [expense(), expense(event_id=str(uuid4()))]}
    assert (await client.post("/expense-batches", json=bad_batch)).status_code == 404
    assert (await client.get("/expenses")).json()["total"] == 0
    good_batch = {"expenses": [expense(120, "transport"), expense(80)]}
    saved = await client.post("/expense-batches", json=good_batch)
    assert [item["amount_paise"] for item in saved.json()["expenses"]] == [12_000, 8_000]


async def test_filtering_sorting_and_pages(client):
    batch = [expense(rupees, "food" if rupees % 2 else "transport") for rupees in range(1, 8)]
    await client.post("/expense-batches", json={"expenses": batch})
    page = (
        await client.get(
            "/expenses", params={"category": "food", "sort": "-amount", "limit": 2, "offset": 1}
        )
    ).json()
    assert page["total"] == 4
    assert [item["amount_paise"] for item in page["items"]] == [500, 300]
    outside = await client.get("/expenses", params={"to": "2026-12-01"})
    assert outside.json()["total"] == 0


async def test_daily_totals_for_the_calendar(client):
    batch = [expense(10), expense(20), expense(5) | {"spent_on": "2026-12-01"}]
    await client.post("/expense-batches", json={"expenses": batch})
    totals = await client.get("/daily-totals", params={"from": "2026-12-01", "to": "2026-12-31"})
    assert totals.json() == [
        {"day": "2026-12-01", "amount_paise": 500},
        {"day": TODAY, "amount_paise": 3_000},
    ]
    too_long = await client.get("/daily-totals", params={"from": "2020-01-01", "to": TODAY})
    assert too_long.status_code == 422


async def test_edit_and_delete(client):
    created = (await client.post("/expenses", json=expense(mood="happy"))).json()
    path = f"/expenses/{created['id']}"
    edited = await client.patch(path, json={"amount_paise": 5_000, "mood": None})
    assert (edited.json()["amount_paise"], edited.json()["mood"]) == (5_000, None)
    assert (await client.patch(path, json={"category": None})).status_code == 422
    assert (await client.delete(path)).status_code == 204
    assert (await client.delete(path)).status_code == 404


async def test_people_cannot_reach_each_others_records(client):
    goal = {"name": "Laptop", "target_paise": 100, "target_date": "2027-06-30"}
    event = {"name": "Goa", "event_date": "2027-01-10", "estimated_cost_paise": 100}
    autopay = {"name": "Rent", "amount_paise": 100, "first_due_on": TODAY}
    paths = [
        f"/{name}/{(await client.post(f'/{name}', json=body)).json()['id']}"
        for name, body in {
            "expenses": expense(),
            "goals": goal,
            "events": event,
            "autopays": autopay,
        }.items()
    ]
    del client.headers["Authorization"]
    client.headers["Authorization"] = f"Bearer {await sign_up(client)}"
    for path in paths:
        assert (await client.delete(path)).status_code == 404, path
        assert (await client.patch(path, json={})).status_code == 404, path


async def test_the_summary_is_never_stale_after_a_change(client):
    before = (await client.get("/summary")).json()["status"]["left_paise"]
    await client.post("/expenses", json=expense(500))
    after = (await client.get("/summary")).json()["status"]["left_paise"]
    assert before - after == 500 * RUPEE


async def test_overspend_recover_and_undo(client):
    for category, rupees in {"entertainment": 1_000, "food": 4_000}.items():
        await client.put(f"/budgets/{category}", json={"limit_paise": rupees * RUPEE})
    await client.post("/expenses", json=expense(1_800, "entertainment"))

    params = {"category": "entertainment"}
    options = (await client.get("/recovery-options", params=params)).json()
    assert options["overspend"]["amount_paise"] == 800 * RUPEE
    availability = {option["strategy"]: option["is_available"] for option in options["options"]}
    assert availability == {
        "absorb": True,
        "spread": True,
        "borrow": True,
        "delay_goal": False,
        "trim_event": False,
    }

    body = {"strategy": "absorb", "category": "entertainment"}
    taps = await asyncio.gather(*(client.post("/recovery-plans", json=body) for _ in range(3)))
    assert sorted(tap.status_code for tap in taps) == [201, 409, 409]

    status = (await client.get("/summary")).json()["status"]
    limits = {item["category"]: item["limit_paise"] for item in status["categories"]}
    assert status["overspends"] == []
    assert limits == {"entertainment": 1_800 * RUPEE, "food": 3_200 * RUPEE}

    [plan] = (await client.get("/recovery-plans")).json()
    assert "₹800 entertainment overspend" in plan["adjustments"][1]["reason"]
    assert (await client.delete(f"/recovery-plans/{plan['id']}")).status_code == 204
    status = (await client.get("/summary")).json()["status"]
    assert status["overspends"] == [{"category": "entertainment", "amount_paise": 800 * RUPEE}]


async def test_goal_contributions_at_the_same_moment_all_count(client):
    body = {
        "name": "Laptop",
        "target_paise": 50_000,
        "target_date": "2027-06-30",
        "note_to_future_self": "You did it!",
    }
    goal = (await client.post("/goals", json=body)).json()
    assert goal["note_to_future_self"] is None
    path = f"/goals/{goal['id']}/contributions"
    await asyncio.gather(*(client.post(path, json={"amount_paise": 10_000}) for _ in range(5)))
    [goal] = (await client.get("/goals")).json()
    assert goal["saved_paise"] == 50_000
    assert goal["note_to_future_self"] == "You did it!"
    assert "first_goal" in (await client.get("/summary")).json()["badges"]


async def test_autopay_audit_flags(client):
    body = {
        "name": "Netflix",
        "amount_paise": 19_900,
        "first_due_on": "2026-10-20",
        "last_used_on": "2026-10-25",
    }
    autopay = (await client.post("/autopays", json=body)).json()
    assert autopay["next_due_on"] == "2026-12-20"
    path = f"/autopays/{autopay['id']}"
    flagged = (await client.patch(path, json={"amount_paise": 24_900})).json()
    assert flagged["flags"] == ["price_increased", "possibly_unused"]
    cancelled = (await client.patch(path, json={"is_cancelled": True})).json()
    assert (cancelled["cancelled_on"], cancelled["next_due_on"]) == (TODAY, None)


async def test_simulation_saves_nothing(client):
    result = (await client.post("/simulations", json={"amount_paise": 25_000 * RUPEE})).json()
    assert result["verdict"] == "not_affordable"
    assert result["shortfall_paise"] == 5_000 * RUPEE
    assert (await client.get("/expenses")).json()["total"] == 0


async def test_survival_mode_and_account_deletion(client):
    profile = await client.patch("/users/me", json={"is_survival_mode": True})
    assert profile.json()["survival_mode_until"] == "2026-12-31"
    assert (await client.delete("/users/me")).status_code == 204
    assert (await client.get("/users/me")).status_code == 401


async def test_cors_allows_only_listed_origins(anonymous):
    preflight = {"Access-Control-Request-Method": "GET"}
    allowed = await anonymous.options(
        "/summary", headers={"Origin": "http://localhost:3000", **preflight}
    )
    refused = await anonymous.options(
        "/summary", headers={"Origin": "https://evil.example", **preflight}
    )
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-origin" not in refused.headers


async def test_without_postgresql_the_api_refuses_instead_of_guessing(client):
    async def broken_db():
        raise OperationalError("SELECT", {}, Exception("connection refused"))
        yield

    app.dependency_overrides[get_db] = broken_db
    response = await client.get("/summary")
    assert response.status_code == 503
    assert response.json()["error"] == "service_unavailable"


async def test_without_redis_the_app_works_and_stops_trying(client, monkeypatch):
    attempts = 0

    class RedisDown:
        def __getattr__(self, name):
            async def fail(*_, **__):
                nonlocal attempts
                attempts += 1
                raise RedisConnectionError("down")

            return fail

    gate = app.state.resources.redis
    monkeypatch.setattr(gate, "_redis", RedisDown())
    monkeypatch.setattr(gate, "_skip_until", 0.0)
    assert (await client.post("/expenses", json=expense())).status_code == 201
    assert (await client.get("/dashboard")).status_code == 200
    assert (await client.get("/summary")).status_code == 200
    assert attempts == 1


async def test_without_redis_logins_are_still_limited(anonymous, monkeypatch):
    monkeypatch.setattr(app.state.resources.redis, "_redis", None)
    body = {"email": f"{uuid4().hex}@example.com", "password": "wrong"}
    codes = [(await anonymous.post("/auth/login", json=body)).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]


async def test_without_mongodb_the_assistant_answers_and_stops_trying(client, monkeypatch):
    attempts = 0

    async def mongodb_down(*_, **__):
        nonlocal attempts
        attempts += 1
        raise ServerSelectionTimeoutError("down")

    documents = app.state.resources.documents
    monkeypatch.setattr(documents, "_turns", SimpleNamespace(find_one=mongodb_down))
    monkeypatch.setattr(documents, "_skip_until", 0.0)
    task = await answer_of(client, await client.post("/messages", json={"text": "chai 20"}))
    assert task["message"]["expense_drafts"][0]["amount_paise"] == 2_000
    assert attempts == 1
