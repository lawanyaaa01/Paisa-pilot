"""Reads simple typed messages without AI, for when Gemini is offline or out of quota.

It covers common English, Hindi and Marathi words in both Latin and Devanagari script.
"""

import re
from collections.abc import Mapping

from app.models import Category, Language, PaymentMethod
from app.services.interpretation import Intent, Interpretation, SpokenExpense

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
AMOUNT = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d{1,2})?)\s*(k\b|hazaar\b|हज़ार|हजार)?", re.I
)
SEPARATOR = re.compile(r"\s+(?:aur|and|ani|plus|और|आणि)\s+|[+;\n]|,(?!\d)", re.I)
FILLER = re.compile(
    r"\b(?:rs|rupees?|rupaye|rupay|inr|for|on|ka|ke|ki|pe|par|spent|paid|kharch|kiya|kiye|"
    r"kele|kela|today|aaj|yesterday|kal|cash|card|upi|gpay|phonepe|paytm)\b"
    r"|(?<!\S)(?:रुपये|रुपए|रुपयांचं|रुपयांचा|रुपयांची|खर्च|किया|किए|केले|केला|का|की|के|पर|मैंने|मी|"
    r"आज|कल|काल|नकद|रोख)(?!\S)|₹",
    re.I,
)

CATEGORY_WORDS: Mapping[Category, tuple[str, ...]] = {
    Category.FOOD: (
        "chai",
        "tea",
        "coffee",
        "lunch",
        "dinner",
        "breakfast",
        "canteen",
        "swiggy",
        "zomato",
        "pizza",
        "vada",
        "samosa",
        "snack",
        "khana",
        "nashta",
        "jevan",
        "restaurant",
        "food",
        "चाय",
        "चहा",
        "कॉफी",
        "खाना",
        "नाश्ता",
        "जेवण",
        "वडा",
        "समोसा",
    ),
    Category.GROCERIES: (
        "grocery",
        "groceries",
        "sabzi",
        "bhaji",
        "doodh",
        "milk",
        "kirana",
        "dmart",
        "blinkit",
        "zepto",
        "vegetables",
        "fruit",
        "सब्ज़ी",
        "सब्जी",
        "भाजी",
        "दूध",
        "किराणा",
        "किराना",
    ),
    Category.TRANSPORT: (
        "auto",
        "metro",
        "bus",
        "train",
        "local",
        "uber",
        "ola",
        "rapido",
        "cab",
        "taxi",
        "petrol",
        "rickshaw",
        "ऑटो",
        "रिक्षा",
        "रिक्शा",
        "मेट्रो",
        "बस",
        "ट्रेन",
        "पेट्रोल",
    ),
    Category.SHOPPING: ("amazon", "flipkart", "myntra", "clothes", "shoes", "kapde", "कपड़े", "कपडे"),
    Category.ENTERTAINMENT: ("movie", "netflix", "spotify", "concert", "game", "फिल्म", "सिनेमा"),
    Category.BILLS: ("rent", "recharge", "electricity", "wifi", "bill", "किराया", "भाडं", "बिल"),
    Category.HEALTH: ("medicine", "doctor", "gym", "pharmacy", "dawai", "दवा", "औषध", "डॉक्टर"),
    Category.EDUCATION: (
        "book",
        "books",
        "fees",
        "course",
        "xerox",
        "print",
        "किताब",
        "पुस्तक",
        "फीस",
    ),
    Category.TRAVEL: ("flight", "hotel", "trip", "irctc", "यात्रा", "प्रवास"),
    Category.PERSONAL_CARE: ("haircut", "salon", "parlour"),
    Category.GIFTS: ("gift", "birthday", "भेट", "तोहफ़ा", "गिफ्ट"),
}

QUESTION_WORDS: Mapping[Intent, tuple[str, ...]] = {
    Intent.ASK_AFFORDABILITY: (
        "afford",
        "can i buy",
        "kharid sak",
        "le sakta",
        "le sakti",
        "gheu shak",
        "खरीद सक",
        "ले सकता",
        "ले सकती",
        "घेऊ शक",
        "परवडेल",
    ),
    Intent.ASK_FORECAST: (
        "run out",
        "will my money last",
        "end of the month",
        "mahine ke end",
        "कब तक चल",
        "किती दिवस पुर",
        "खत्म हो",
        "संपतील",
    ),
    Intent.ASK_GOALS: ("goal", "goals", "लक्ष्य", "ध्येय"),
    Intent.ASK_AUTOPAYS: ("autopay", "subscription", "emi due", "next bill", "ऑटोपे", "सब्सक्रिप्शन"),
    Intent.ASK_BALANCE: (
        "how much",
        "safe to spend",
        "balance",
        "kitna bacha",
        "kitne bache",
        "kiti shillak",
        "kitna kharch kar",
        "कितना बचा",
        "कितने बचे",
        "कितना खर्च कर",
        "किती शिल्लक",
        "किती उरले",
        "किती खर्च कर",
    ),
}

NO_SPEND_WORDS = (
    "nothing",
    "no spend",
    "zero",
    "kuch nahi",
    "kuch nahin",
    "kahi nahi",
    "कुछ नहीं",
    "काही नाही",
    "काहीच नाही",
)
YESTERDAY_WORDS = ("yesterday", "kal", "कल", "काल")
CASH_WORDS = ("cash", "नकद", "रोख")
CARD_WORDS = ("card", "कार्ड")
MARATHI_WORDS = (
    "आहे",
    "आणि",
    "किती",
    "शिल्लक",
    "केला",
    "केले",
    "काल",
    "मी",
    "चहा",
    "भाजी",
    "ani",
    "aahe",
    "kiti",
    "shillak",
    "kela",
    "kele",
)
HINDI_WORDS = ("aur", "kitna", "kitne", "kal", "aaj", "kiya", "hai", "ka", "ke", "khana", "bacha")
DEVANAGARI = re.compile(r"[\u0900-\u097F]")


def parse_offline(
    text: str, preferred_language: Language, learned: Mapping[str, Category]
) -> Interpretation:
    normalised = text.translate(DEVANAGARI_DIGITS).lower()
    intent = _find_question(normalised)
    amount, _ = _take_amount(normalised)
    expenses: list[SpokenExpense] = []
    if intent is None:
        expenses = [
            expense
            for segment in SEPARATOR.split(normalised)
            if (expense := _parse_segment(segment, learned)) is not None
        ]
        if expenses:
            intent = Intent.LOG_EXPENSES
        elif _contains(normalised, NO_SPEND_WORDS):
            intent = Intent.LOG_NO_SPEND
        else:
            intent = Intent.UNKNOWN

    is_affordability = intent is Intent.ASK_AFFORDABILITY
    return Interpretation(
        transcript=text,
        language=_guess_language(normalised, preferred_language),
        intent=intent,
        expenses=expenses,
        purchase_amount_rupees=amount if is_affordability else None,
        purchase_category=_find_category(normalised, learned) if is_affordability else None,
        days_ago_without_spending=(
            int(_contains(normalised, YESTERDAY_WORDS)) if intent is Intent.LOG_NO_SPEND else None
        ),
    )


def _contains(text: str, words: tuple[str, ...]) -> bool:
    # \b does not work next to Devanagari vowel signs, so match on surrounding spaces instead.
    padded = f" {re.sub(r'[^\w\u0900-\u097F]+', ' ', text)} "
    return any(f" {word} " in padded for word in words)


def _find_question(text: str) -> Intent | None:
    for intent, phrases in QUESTION_WORDS.items():
        if any(phrase in text for phrase in phrases):
            return intent
    return None


def _take_amount(text: str) -> tuple[float | None, str]:
    match = AMOUNT.search(text)
    if match is None:
        return None, text
    amount = float(match.group(1).replace(",", ""))
    if match.group(2):
        amount *= 1000
    return amount, text[: match.start()] + " " + text[match.end() :]


def _find_category(text: str, learned: Mapping[str, Category]) -> Category | None:
    for phrase, category in learned.items():
        if phrase and phrase in text:
            return category
    for category, words in CATEGORY_WORDS.items():
        if _contains(text, words):
            return category
    return None


def _parse_segment(segment: str, learned: Mapping[str, Category]) -> SpokenExpense | None:
    amount, description = _take_amount(segment)
    category = _find_category(description, learned)
    if amount is None and category is None:
        return None
    payment_method = PaymentMethod.UPI
    if _contains(description, CASH_WORDS):
        payment_method = PaymentMethod.CASH
    elif _contains(description, CARD_WORDS):
        payment_method = PaymentMethod.CARD
    return SpokenExpense(
        amount_rupees=amount,
        category=category or Category.OTHER,
        merchant=None,
        note=" ".join(FILLER.sub(" ", f"{description} ").split())[:80],
        days_ago=1 if _contains(description, YESTERDAY_WORDS) else 0,
        payment_method=payment_method,
        confidence=0.7 if category else 0.4,
    )


def _guess_language(text: str, preferred: Language) -> Language:
    if _contains(text, MARATHI_WORDS):
        return Language.MARATHI
    if DEVANAGARI.search(text):
        return Language.MARATHI if preferred is Language.MARATHI else Language.HINDI
    if _contains(text, HINDI_WORDS):
        return Language.HINDI
    return Language.ENGLISH
