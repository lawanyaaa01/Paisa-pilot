"""The shape every message is reduced to, whether Gemini or the offline parser read it."""

from enum import StrEnum

from pydantic import BaseModel, Field

from app.models import Category, Language, PaymentMethod


class Intent(StrEnum):
    LOG_EXPENSES = "log_expenses"
    LOG_NO_SPEND = "log_no_spend"
    SET_GOAL = "set_goal"
    SET_INCOME = "set_income"
    ASK_BALANCE = "ask_balance"
    ASK_AFFORDABILITY = "ask_affordability"
    ASK_FORECAST = "ask_forecast"
    ASK_GOALS = "ask_goals"
    ASK_AUTOPAYS = "ask_autopays"
    UNKNOWN = "unknown"


class SpokenExpense(BaseModel):
    amount_rupees: float | None
    category: Category
    merchant: str | None
    note: str
    days_ago: int = Field(ge=0, le=366)
    payment_method: PaymentMethod
    confidence: float = Field(ge=0, le=1)


class SpokenGoal(BaseModel):
    name: str
    amount_rupees: float | None
    target_date: str | None


class Interpretation(BaseModel):
    transcript: str
    language: Language
    intent: Intent
    expenses: list[SpokenExpense] = []
    purchase_amount_rupees: float | None = None
    purchase_category: Category | None = None
    days_ago_without_spending: int | None = Field(default=None, ge=0, le=366)
    goal: SpokenGoal | None = None
    income_rupees: float | None = None
