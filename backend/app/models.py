"""ORM tables. Every money column is an integer number of paise, never a float."""

from datetime import date, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    LargeBinary,
    MetaData,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Category(StrEnum):
    FOOD = "food"
    GROCERIES = "groceries"
    TRANSPORT = "transport"
    SHOPPING = "shopping"
    ENTERTAINMENT = "entertainment"
    BILLS = "bills"
    HEALTH = "health"
    EDUCATION = "education"
    TRAVEL = "travel"
    PERSONAL_CARE = "personal_care"
    GIFTS = "gifts"
    OTHER = "other"


# People can change this list on the Me page.
PROTECTED_AT_FIRST = (Category.BILLS, Category.HEALTH, Category.EDUCATION)


class Language(StrEnum):
    ENGLISH = "en"
    HINDI = "hi"
    MARATHI = "mr"


class PaymentMethod(StrEnum):
    UPI = "upi"
    CASH = "cash"
    CARD = "card"
    OTHER = "other"


class Mood(StrEnum):
    HAPPY = "happy"
    NEUTRAL = "neutral"
    STRESSED = "stressed"
    BORED = "bored"


class ExpenseSource(StrEnum):
    MANUAL = "manual"
    TEXT = "text"
    VOICE = "voice"
    RECEIPT = "receipt"


class Frequency(StrEnum):
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"


class RecoveryStrategy(StrEnum):
    ABSORB = "absorb"
    SPREAD = "spread"
    BORROW = "borrow"
    DELAY_GOAL = "delay_goal"
    TRIM_EVENT = "trim_event"


class AdjustmentTarget(StrEnum):
    POOL = "pool"
    CATEGORY = "category"
    GOAL = "goal"
    EVENT = "event"


class SuggestionKind(StrEnum):
    TRIM_HABIT = "trim_habit"
    TRIM_CATEGORY = "trim_category"
    REVIEW_AUTOPAY = "review_autopay"
    FEED_GULLAK = "feed_gullak"
    FILL_DAYS = "fill_days"


class SuggestionStatus(StrEnum):
    IDEA = "idea"
    ACCEPTED = "accepted"
    DONE = "done"
    MISSED = "missed"
    DISMISSED = "dismissed"


class Writer(StrEnum):
    """Who worded a piece of text. The numbers in it always come from the planner."""

    GEMINI = "gemini"
    TEMPLATE = "template"


class AiTaskKind(StrEnum):
    MESSAGE = "message"
    VOICE = "voice"
    BILL = "bill"
    GOAL_EXPLANATION = "goal_explanation"
    COACH = "coach"


class AiTaskStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


def text_enum(enum_class: type[StrEnum]) -> Enum:
    """Store the enum's value as plain text, so adding a member needs no ALTER TYPE."""
    return Enum(
        enum_class,
        native_enum=False,
        length=32,
        values_callable=lambda members: [member.value for member in members],
    )


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class RecordMixin:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OwnedMixin(RecordMixin):
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class User(RecordMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("payday BETWEEN 1 AND 31", name="payday_range"),
        CheckConstraint("reminder_hour BETWEEN 0 AND 23", name="reminder_hour_range"),
    )

    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(60))
    language: Mapped[Language] = mapped_column(text_enum(Language), default=Language.ENGLISH)
    monthly_income_paise: Mapped[int | None] = mapped_column(BigInteger)
    payday: Mapped[int] = mapped_column(default=1)
    # The day they joined. Money left on that day can be given, otherwise it is worked out.
    tracking_started_on: Mapped[date] = mapped_column(Date)
    opening_balance_paise: Mapped[int | None] = mapped_column(BigInteger)
    survival_mode_until: Mapped[date | None] = mapped_column(Date)
    # Categories the planner must never suggest cutting.
    protected_categories: Mapped[list[str]] = mapped_column(
        JSONB, default=lambda: [category.value for category in PROTECTED_AT_FIRST]
    )
    reminder_hour: Mapped[int | None] = mapped_column(default=21)
    last_reminded_on: Mapped[date | None] = mapped_column(Date)
    last_coached_on: Mapped[date | None] = mapped_column(Date)


class RefreshToken(OwnedMixin, Base):
    __tablename__ = "refresh_tokens"

    # Tokens from one login share a family, so a stolen token can end the whole session.
    family_id: Mapped[UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Budget(OwnedMixin, Base):
    __tablename__ = "budgets"
    __table_args__ = (
        UniqueConstraint("user_id", "category"),
        CheckConstraint("limit_paise >= 0", name="limit_not_negative"),
    )

    category: Mapped[Category] = mapped_column(text_enum(Category))
    limit_paise: Mapped[int] = mapped_column(BigInteger)


class Event(OwnedMixin, Base):
    __tablename__ = "events"
    __table_args__ = (CheckConstraint("estimated_cost_paise >= 0", name="cost_not_negative"),)

    name: Mapped[str] = mapped_column(String(80))
    event_date: Mapped[date] = mapped_column(Date)
    estimated_cost_paise: Mapped[int] = mapped_column(BigInteger)
    saving_started_on: Mapped[date] = mapped_column(Date)


class Receipt(OwnedMixin, Base):
    __tablename__ = "receipts"

    # Only the object key is stored; the file itself lives in object storage.
    object_key: Mapped[str] = mapped_column(String(255), unique=True)
    content_type: Mapped[str] = mapped_column(String(50))
    size_bytes: Mapped[int]


class Expense(OwnedMixin, Base):
    __tablename__ = "expenses"
    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="amount_positive"),
        UniqueConstraint("user_id", "client_reference"),
        Index("ix_expenses_user_id_spent_on", "user_id", "spent_on"),
    )

    amount_paise: Mapped[int] = mapped_column(BigInteger)
    category: Mapped[Category] = mapped_column(text_enum(Category))
    spent_on: Mapped[date] = mapped_column(Date)
    merchant: Mapped[str | None] = mapped_column(String(80))
    note: Mapped[str | None] = mapped_column(String(200))
    payment_method: Mapped[PaymentMethod] = mapped_column(
        text_enum(PaymentMethod), default=PaymentMethod.UPI
    )
    mood: Mapped[Mood | None] = mapped_column(text_enum(Mood))
    source: Mapped[ExpenseSource] = mapped_column(
        text_enum(ExpenseSource), default=ExpenseSource.MANUAL
    )
    # Generated by the client, so retrying a slow request never saves the expense twice.
    client_reference: Mapped[UUID | None]
    event_id: Mapped[UUID | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"))
    receipt_id: Mapped[UUID | None] = mapped_column(ForeignKey("receipts.id", ondelete="SET NULL"))


class Autopay(OwnedMixin, Base):
    __tablename__ = "autopays"
    __table_args__ = (CheckConstraint("amount_paise > 0", name="amount_positive"),)

    name: Mapped[str] = mapped_column(String(80))
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    previous_amount_paise: Mapped[int | None] = mapped_column(BigInteger)
    category: Mapped[Category] = mapped_column(text_enum(Category), default=Category.BILLS)
    frequency: Mapped[Frequency] = mapped_column(text_enum(Frequency), default=Frequency.MONTHLY)
    first_due_on: Mapped[date] = mapped_column(Date)
    last_used_on: Mapped[date | None] = mapped_column(Date)
    cancelled_on: Mapped[date | None] = mapped_column(Date)


class Goal(OwnedMixin, Base):
    __tablename__ = "goals"
    __table_args__ = (
        CheckConstraint("target_paise > 0", name="target_positive"),
        CheckConstraint("saved_paise >= 0", name="saved_not_negative"),
    )

    name: Mapped[str] = mapped_column(String(80))
    target_paise: Mapped[int] = mapped_column(BigInteger)
    saved_paise: Mapped[int] = mapped_column(BigInteger, default=0)
    target_date: Mapped[date] = mapped_column(Date)
    is_paused: Mapped[bool] = mapped_column(default=False)
    note_to_future_self: Mapped[str | None] = mapped_column(String(500))
    # The robot's written explanation, and a fingerprint of the numbers it was written for.
    explanation: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    explanation_key: Mapped[str | None] = mapped_column(String(64))


class GoalContribution(OwnedMixin, Base):
    __tablename__ = "goal_contributions"
    __table_args__ = (CheckConstraint("amount_paise > 0", name="amount_positive"),)

    goal_id: Mapped[UUID] = mapped_column(ForeignKey("goals.id", ondelete="CASCADE"), index=True)
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    contributed_on: Mapped[date] = mapped_column(Date)


class RecoveryPlan(OwnedMixin, Base):
    __tablename__ = "recovery_plans"

    strategy: Mapped[RecoveryStrategy] = mapped_column(text_enum(RecoveryStrategy))
    category: Mapped[Category | None] = mapped_column(text_enum(Category))
    overspend_paise: Mapped[int] = mapped_column(BigInteger)
    cycle_start: Mapped[date] = mapped_column(Date)


class BudgetAdjustment(OwnedMixin, Base):
    """One explainable change to a limit. Deleting its plan reverses it."""

    __tablename__ = "budget_adjustments"
    __table_args__ = (Index("ix_budget_adjustments_user_id_cycle", "user_id", "cycle_start"),)

    recovery_plan_id: Mapped[UUID] = mapped_column(
        ForeignKey("recovery_plans.id", ondelete="CASCADE"), index=True
    )
    cycle_start: Mapped[date] = mapped_column(Date)
    target: Mapped[AdjustmentTarget] = mapped_column(text_enum(AdjustmentTarget))
    # A category name, or the id of a goal or event. Empty for the overall pool.
    target_key: Mapped[str] = mapped_column(String(36), default="")
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(String(200))


class NoSpendDay(OwnedMixin, Base):
    """A day the person confirmed as "I spent nothing", so it is not estimated."""

    __tablename__ = "no_spend_days"
    __table_args__ = (UniqueConstraint("user_id", "day"),)

    day: Mapped[date] = mapped_column(Date)


class Suggestion(OwnedMixin, Base):
    """One idea from the robot. It stays on the dashboard until it is settled."""

    __tablename__ = "suggestions"
    __table_args__ = (Index("ix_suggestions_user_id_status", "user_id", "status"),)

    goal_id: Mapped[UUID | None] = mapped_column(ForeignKey("goals.id", ondelete="CASCADE"))
    kind: Mapped[SuggestionKind] = mapped_column(text_enum(SuggestionKind))
    status: Mapped[SuggestionStatus] = mapped_column(
        text_enum(SuggestionStatus), default=SuggestionStatus.IDEA
    )
    # What the idea is about, such as "food" or an autopay id, so it is not repeated.
    subject: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(120))
    reason: Mapped[str] = mapped_column(String(400))
    steps: Mapped[list[str]] = mapped_column(JSONB)
    written_by: Mapped[Writer] = mapped_column(text_enum(Writer))
    category: Mapped[Category | None] = mapped_column(text_enum(Category))
    # Monthly spending before and after for trims, or a single amount for the other kinds.
    baseline_paise: Mapped[int] = mapped_column(BigInteger, default=0)
    target_paise: Mapped[int] = mapped_column(BigInteger, default=0)
    days_sooner: Mapped[int] = mapped_column(default=0)
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_on: Mapped[date | None] = mapped_column(Date)
    settled_on: Mapped[date | None] = mapped_column(Date)


class AiTask(OwnedMixin, Base):
    """A request waiting for, or answered by, Gemini. This table is the job queue."""

    __tablename__ = "ai_tasks"
    __table_args__ = (Index("ix_ai_tasks_status_created_at", "status", "created_at"),)

    kind: Mapped[AiTaskKind] = mapped_column(text_enum(AiTaskKind))
    status: Mapped[AiTaskStatus] = mapped_column(
        text_enum(AiTaskStatus), default=AiTaskStatus.QUEUED
    )
    request: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # A recording or bill, wiped as soon as the task finishes.
    attachment: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    attachment_type: Mapped[str | None] = mapped_column(String(50))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    problem: Mapped[str | None] = mapped_column(String(200))
    attempts: Mapped[int] = mapped_column(default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PushSubscription(OwnedMixin, Base):
    """A browser that agreed to receive the end-of-day reminder."""

    __tablename__ = "push_subscriptions"

    endpoint: Mapped[str] = mapped_column(String(1000), unique=True)
    public_key: Mapped[str] = mapped_column(String(200))
    auth_secret: Mapped[str] = mapped_column(String(100))
