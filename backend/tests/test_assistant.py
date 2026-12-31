"""Understanding messages, with Gemini faked and with the offline parser."""

import pytest

from app.models import Category, Language, PaymentMethod
from app.services.interpretation import Intent
from app.services.money import format_rupees, rupees_to_paise
from app.services.number_check import uses_only_known_numbers
from app.services.offline_parser import parse_offline
from app.services.replies import CATEGORY_NAMES, REPLIES
from tests.conftest import answer_of

RUPEE = 100


def gemini_expense(amount: float | None, note: str, category: str = "food", days_ago: int = 0):
    return {
        "amount_rupees": amount,
        "category": category,
        "merchant": None,
        "note": note,
        "days_ago": days_ago,
        "payment_method": "upi",
        "confidence": 0.95,
    }


def gemini_answer(intent: str, language: str = "en", **extra):
    return {
        "transcript": "spoken words",
        "language": language,
        "intent": intent,
        "expenses": [],
        "purchase_amount_rupees": None,
        "purchase_category": None,
        **extra,
    }


async def say_to(client, body):
    return (await answer_of(client, await client.post("/messages", json=body)))["message"]


@pytest.mark.parametrize(
    ("text", "expected", "language"),
    [
        (
            "120 auto aur 80 chai",
            [(120, Category.TRANSPORT), (80, Category.FOOD)],
            Language.HINDI,
        ),
        ("spent 250 on lunch", [(250, Category.FOOD)], Language.ENGLISH),
        ("metro 40, coffee 1,250.50", [(40, "transport"), (1250.5, "food")], Language.ENGLISH),
        ("१२० रिक्षा आणि ८० चहा", [(120, "transport"), (80, "food")], Language.MARATHI),
        ("दूध 60 और सब्ज़ी 140", [(60, "groceries"), (140, "groceries")], Language.HINDI),
        ("rent 8k", [(8000, Category.BILLS)], Language.ENGLISH),
    ],
)
def test_offline_parser_reads_three_languages(text, expected, language):
    result = parse_offline(text, Language.ENGLISH, {})
    assert result.intent is Intent.LOG_EXPENSES
    assert [(item.amount_rupees, item.category) for item in result.expenses] == expected
    assert result.language is language


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("can i afford shoes for 2000", Intent.ASK_AFFORDABILITY),
        ("aaj kitna kharch kar sakta hoon", Intent.ASK_BALANCE),
        ("किती शिल्लक आहे", Intent.ASK_BALANCE),
        ("when is my next bill", Intent.ASK_AUTOPAYS),
        ("nothing today", Intent.LOG_NO_SPEND),
        ("आज काहीच नाही", Intent.LOG_NO_SPEND),
        ("hello", Intent.UNKNOWN),
    ],
)
def test_offline_parser_spots_questions(text, intent):
    assert parse_offline(text, Language.ENGLISH, {}).intent is intent


def test_offline_parser_reads_cash_yesterday_and_past_corrections():
    [item] = parse_offline(
        "kal 300 cash protein bar", Language.ENGLISH, {"protein bar": Category.HEALTH}
    ).expenses
    assert item.days_ago == 1
    assert item.payment_method is PaymentMethod.CASH
    assert item.category is Category.HEALTH
    assert item.note == "protein bar"


def test_every_reply_exists_in_every_language_with_the_same_blanks():
    for sentences in [*REPLIES.values(), *CATEGORY_NAMES.values()]:
        assert set(sentences) == set(Language)
        blanks = [
            sorted(part.split("}")[0] for part in sentence.split("{")[1:])
            for sentence in sentences.values()
        ]
        assert blanks[0] == blanks[1] == blanks[2]
    assert set(CATEGORY_NAMES) == {category.value for category in Category}


def test_money_formatting():
    assert format_rupees(1234567_00) == "₹12,34,567"
    assert format_rupees(-5_50) == "-₹5.50"
    assert rupees_to_paise(19.99) == 1999


def test_ai_text_may_only_repeat_known_numbers():
    facts = '{"spent": "₹1,250", "days": 14}'
    assert uses_only_known_numbers("You spent ₹1,250. १४ days left.", facts)
    assert not uses_only_known_numbers("Save ₹500 today.", facts)


async def test_text_becomes_drafts_and_saves_nothing(client, gemini):
    gemini.answers.append(
        gemini_answer(
            "log_expenses",
            "hi",
            expenses=[
                gemini_expense(120, "auto", "transport"),
                gemini_expense(80, "chai", days_ago=1),
            ],
        )
    )
    reply = await say_to(client, {"text": "120 auto aur kal 80 chai"})
    assert [draft["amount_paise"] for draft in reply["expense_drafts"]] == [12_000, 8_000]
    assert [draft["spent_on"] for draft in reply["expense_drafts"]] == ["2026-12-18", "2026-12-17"]
    assert reply["reply"] == "मैंने सुना: ₹120 auto, ₹80 chai। सेव कर दूँ?"
    assert (await client.get("/expenses")).json()["total"] == 0


async def test_a_missing_amount_is_asked_for_and_the_answer_is_joined_up(client, gemini):
    gemini.answers.append(gemini_answer("log_expenses", expenses=[gemini_expense(None, "chai")]))
    first = await say_to(client, {"text": "had chai"})
    assert first["is_question"] is True
    assert first["reply"] == "How much was chai?"
    assert first["expense_drafts"][0]["amount_paise"] is None

    gemini.answers.append(gemini_answer("log_expenses", expenses=[gemini_expense(20, "chai")]))
    second = await say_to(client, {"text": "20"})
    assert "Question the assistant just asked: How much was chai?" in gemini.requests[-1]
    assert second["expense_drafts"][0]["amount_paise"] == 2_000


async def test_repeated_phrases_do_not_call_gemini_again(client, gemini):
    gemini.answers.append(
        gemini_answer("log_expenses", expenses=[gemini_expense(40, "metro", "transport")])
    )
    first = await say_to(client, {"text": "metro 40"})
    second = await say_to(client, {"text": "metro 40"})
    assert first == second
    assert len(gemini.requests) == 1


async def test_text_still_works_when_gemini_is_down(client):
    reply = await say_to(client, {"text": "120 auto aur 80 chai"})
    assert reply["interpreted_by"] == "offline_rules"
    assert len(reply["expense_drafts"]) == 2


async def test_answers_use_the_engines_numbers(client, gemini):
    summary = (await client.get("/summary")).json()["status"]
    gemini.answers.append(gemini_answer("ask_balance", "mr"))
    reply = (await say_to(client, {"text": "किती शिल्लक आहे"}))["reply"]
    assert format_rupees(summary["safe_today_paise"]) in reply
    assert "31 डिसेंबर" in reply

    gemini.answers.append(
        gemini_answer(
            "ask_affordability", purchase_amount_rupees=50_000, purchase_category="shopping"
        )
    )
    reply = (await say_to(client, {"text": "can I buy a phone"}))["reply"]
    assert reply == "Not this month. You would be ₹30,000 short."


async def test_voice_message(client, gemini):
    gemini.answers.append(gemini_answer("log_expenses", expenses=[gemini_expense(250, "lunch")]))
    response = await client.post(
        "/voice-messages",
        files={"file": ("clip.webm", b"\x1aE\xdf\xa3" + b"0" * 50, "audio/webm")},
        data={"language": "mr"},
    )
    task = await answer_of(client, response)
    assert task["message"]["expense_drafts"][0]["amount_paise"] == 250 * RUPEE
    # Handled answers are cleared, so nothing about them is left behind.
    assert (await client.delete(f"/ai-tasks/{task['id']}")).status_code == 204
    assert (await client.get("/ai-tasks")).json() == []


async def test_a_failed_recording_can_be_tried_again_without_recording_again(client, gemini):
    fake = await client.post("/voice-messages", files={"file": ("a.webm", b"<html>", "audio/webm")})
    assert (fake.status_code, fake.json()["error"]) == (415, "unsupported_file")
    huge = await client.post(
        "/voice-messages", files={"file": ("a.webm", b"\x1aE\xdf\xa3" * 1_100_000, "audio/webm")}
    )
    assert huge.status_code == 413
    down = await client.post(
        "/voice-messages", files={"file": ("a.ogg", b"OggS" + b"0" * 9, "audio/ogg")}
    )
    failed = await answer_of(client, down)
    assert failed["status"] == "failed"
    assert "Nothing was lost" in failed["problem"]

    gemini.answers.append(gemini_answer("log_expenses", expenses=[gemini_expense(90, "auto")]))
    retried = await answer_of(client, await client.post(f"/ai-tasks/{failed['id']}/retries"))
    assert retried["message"]["expense_drafts"][0]["amount_paise"] == 90 * RUPEE


async def test_corrected_categories_are_remembered(client, gemini):
    await client.post(
        "/expenses",
        json={
            "amount_paise": 30_000,
            "category": "health",
            "suggested_category": "food",
            "note": "Protein Bar",
            "spent_on": "2026-12-18",
        },
    )
    gemini.answers.append(gemini_answer("unknown"))
    await say_to(client, {"text": "anything"})
    assert "protein bar = health" in gemini.requests[-1]


async def test_spoken_reply_is_audio(client):
    response = await client.post("/speech-clips", json={"text": "नमस्कार"})
    assert response.headers["content-type"] == "audio/wav"


async def test_a_day_story_fills_in_what_the_person_usually_pays(client, gemini):
    for day in ("2026-12-14", "2026-12-15", "2026-12-16"):
        body = {"amount_paise": 20 * RUPEE, "category": "food", "note": "Chai", "spent_on": day}
        await client.post("/expenses", json=body)
    gemini.answers.append(
        gemini_answer(
            "log_expenses",
            expenses=[gemini_expense(None, "chai"), gemini_expense(60, "bus", "transport")],
        )
    )
    reply = await say_to(client, {"text": "had my chai, then took the bus for 60"})
    chai, bus = reply["expense_drafts"]
    assert (chai["amount_paise"], chai["is_usual_amount"]) == (20 * RUPEE, True)
    assert (bus["amount_paise"], bus["is_usual_amount"]) == (60 * RUPEE, False)
    assert reply["is_question"] is False


async def test_goals_income_and_empty_days_can_be_spoken(client, gemini):
    goal = {"name": "Goa trip", "amount_rupees": 30000, "target_date": "2027-05-31"}
    gemini.answers += [
        gemini_answer("set_goal", goal=goal),
        gemini_answer("set_income", income_rupees=25000),
        gemini_answer("log_no_spend", days_ago_without_spending=1),
    ]
    reply = await say_to(client, {"text": "I want to go to Goa"})
    assert reply["goal_draft"] == {
        "name": "Goa trip",
        "target_paise": 30_000 * RUPEE,
        "target_date": "2027-05-31",
    }
    assert (await say_to(client, {"text": "I earn 25k"}))["income_paise"] == 25_000 * RUPEE
    assert (await say_to(client, {"text": "nothing"}))["no_spend_day"] == "2026-12-17"


async def test_a_bill_is_read_without_file_storage(client, gemini):
    printed = {
        "amount_rupees": 640.5,
        "category": "entertainment",
        "merchant": "PVR",
        "note": "movie tickets",
        "spent_on": "2026-12-16",
        "confidence": 0.9,
    }
    gemini.answers.append({"expenses": [printed]})
    files = {"file": ("ticket.jpg", b"\xff\xd8\xff" + b"0" * 20, "image/jpeg")}
    task = await answer_of(client, await client.post("/receipts", files=files))
    [draft] = task["bill"]["expense_drafts"]
    assert (draft["amount_paise"], draft["spent_on"]) == (640_50, "2026-12-16")
    assert task["bill"]["receipt_id"] is None
