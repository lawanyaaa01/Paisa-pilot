"""Request and response models. Money is always whole paise in a field ending `_paise`."""

from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.models import (
    AdjustmentTarget,
    AiTaskKind,
    AiTaskStatus,
    Category,
    ExpenseSource,
    Frequency,
    Language,
    Mood,
    PaymentMethod,
    RecoveryStrategy,
    SuggestionKind,
    SuggestionStatus,
    Writer,
)
from app.services.budget_health import Verdict
from app.services.goal_planner import PlanChoice
from app.services.goal_planner import Verdict as GoalVerdict
from app.services.money import MAX_AMOUNT_PAISE
from app.services.spending_history import DayKind

PositivePaise = Annotated[int, Field(gt=0, le=MAX_AMOUNT_PAISE)]
NonNegativePaise = Annotated[int, Field(ge=0, le=MAX_AMOUNT_PAISE)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Password = Annotated[str, StringConstraints(min_length=10, max_length=128)]

CLEARABLE_FIELDS = frozenset(
    {"merchant", "note", "mood", "event_id", "last_used_on", "reminder_hour"}
)


class RequestModel(BaseModel):
    """Rejects unknown fields, so a typo is an error instead of a silent no-op."""

    model_config = ConfigDict(extra="forbid")


class PatchModel(RequestModel):
    """Partial update. Only optional columns may be cleared by sending null."""

    @model_validator(mode="after")
    def reject_unexpected_nulls(self) -> Self:
        for name in self.model_fields_set:
            if getattr(self, name) is None and name not in CLEARABLE_FIELDS:
                raise ValueError(f"{name} cannot be null")
        return self


class ResponseModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ErrorResponse(BaseModel):
    error: str = Field(examples=["not_found"])
    field: str | None = Field(default=None, examples=["amount_paise"])
    message: str = Field(examples=["This expense no longer exists."])


class Page[Item](BaseModel):
    items: list[Item]
    total: int
    limit: int
    offset: int


# Accounts


class RegisterRequest(RequestModel):
    email: EmailStr
    password: Password
    display_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
    ]
    language: Language = Language.ENGLISH

    @field_validator("email")
    @classmethod
    def lower_case_email(cls, value: str) -> str:
        return value.lower()


class LoginRequest(RequestModel):
    email: EmailStr
    password: Annotated[str, StringConstraints(max_length=128)]

    @field_validator("email")
    @classmethod
    def lower_case_email(cls, value: str) -> str:
        return value.lower()


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105  # OAuth token type, not a secret
    expires_in_seconds: int


class UserResponse(ResponseModel):
    id: UUID
    email: EmailStr
    display_name: str
    language: Language
    monthly_income_paise: int | None
    payday: int
    tracking_started_on: date
    survival_mode_until: date | None
    protected_categories: list[Category]
    reminder_hour: int | None


class UserUpdate(PatchModel):
    display_name: Name | None = None
    language: Language | None = None
    monthly_income_paise: NonNegativePaise | None = None
    payday: Annotated[int, Field(ge=1, le=31)] | None = None
    opening_balance_paise: NonNegativePaise | None = None
    is_survival_mode: bool | None = None
    protected_categories: list[Category] | None = Field(
        default=None, description="Categories the planner never suggests cutting."
    )
    reminder_hour: Annotated[int, Field(ge=0, le=23)] | None = Field(
        default=None, description="Hour of the end-of-day reminder. Null switches it off."
    )


# Expenses


class ExpenseFields(RequestModel):
    amount_paise: PositivePaise
    category: Category
    spent_on: date
    merchant: Name | None = None
    note: ShortText | None = None
    payment_method: PaymentMethod = PaymentMethod.UPI
    mood: Mood | None = None
    event_id: UUID | None = None


class ExpenseCreate(ExpenseFields):
    source: ExpenseSource = ExpenseSource.MANUAL
    client_reference: UUID | None = Field(
        default=None, description="Any UUID you generate. Sending it again never saves twice."
    )
    receipt_id: UUID | None = None
    suggested_category: Category | None = Field(
        default=None, description="What the assistant suggested, so corrections can be learned."
    )


class ExpenseBatchCreate(RequestModel):
    expenses: Annotated[list[ExpenseCreate], Field(min_length=1, max_length=50)]


class ExpenseUpdate(PatchModel):
    amount_paise: PositivePaise | None = None
    category: Category | None = None
    spent_on: date | None = None
    merchant: Name | None = None
    note: ShortText | None = None
    payment_method: PaymentMethod | None = None
    mood: Mood | None = None
    event_id: UUID | None = None


class ExpenseResponse(ResponseModel):
    id: UUID
    amount_paise: int
    category: Category
    spent_on: date
    merchant: str | None
    note: str | None
    payment_method: PaymentMethod
    mood: Mood | None
    source: ExpenseSource
    event_id: UUID | None
    receipt_id: UUID | None
    created_at: datetime


class ExpenseBatchResponse(BaseModel):
    expenses: list[ExpenseResponse]


class DailyTotalResponse(ResponseModel):
    day: date
    amount_paise: int


class ExpenseSort(StrEnum):
    NEWEST = "-spent_on"
    OLDEST = "spent_on"
    LARGEST = "-amount"
    SMALLEST = "amount"


# Budgets, autopays, goals and events


class BudgetWrite(RequestModel):
    limit_paise: NonNegativePaise


class BudgetResponse(ResponseModel):
    category: Category
    limit_paise: int


class AutopayCreate(RequestModel):
    name: Name
    amount_paise: PositivePaise
    category: Category = Category.BILLS
    frequency: Frequency = Frequency.MONTHLY
    first_due_on: date
    last_used_on: date | None = None


class AutopayUpdate(PatchModel):
    name: Name | None = None
    amount_paise: PositivePaise | None = None
    category: Category | None = None
    frequency: Frequency | None = None
    first_due_on: date | None = None
    last_used_on: date | None = None
    is_cancelled: bool | None = None


class AutopayFlag(StrEnum):
    PRICE_INCREASED = "price_increased"
    POSSIBLY_UNUSED = "possibly_unused"


class AutopayResponse(BaseModel):
    id: UUID
    name: str
    amount_paise: int
    previous_amount_paise: int | None
    category: Category
    frequency: Frequency
    first_due_on: date
    next_due_on: date | None
    last_used_on: date | None
    cancelled_on: date | None
    monthly_cost_paise: int
    flags: list[AutopayFlag]


class GoalCheck(RequestModel):
    """The three things a person decides. Everything else is worked out."""

    target_paise: PositivePaise
    target_date: date
    saved_paise: NonNegativePaise = 0


class GoalCreate(GoalCheck):
    name: Name
    note_to_future_self: Annotated[str, StringConstraints(max_length=500)] | None = None


class GoalUpdate(PatchModel):
    name: Name | None = None
    target_paise: PositivePaise | None = None
    target_date: date | None = None
    is_paused: bool | None = None


class GoalPreviewResponse(BaseModel):
    verdict: GoalVerdict
    expected_on: date | None
    needed_monthly_paise: int
    saving_monthly_paise: int
    gap_monthly_paise: int
    is_rough_guess: bool


class SavedPoint(BaseModel):
    day: date
    saved_paise: int


class GoalResponse(BaseModel):
    id: UUID
    name: str
    target_paise: int
    saved_paise: int
    target_date: date
    started_on: date
    is_paused: bool
    is_reached: bool
    note_to_future_self: str | None = Field(description="Stays hidden until the goal is reached.")
    verdict: GoalVerdict
    expected_on: date | None = Field(description="When it is reached if nothing changes.")
    needed_monthly_paise: int = Field(description="What this goal needs each month to be on time.")
    share_paise: int = Field(description="The part of the monthly saving that goes to it now.")
    gap_monthly_paise: int = Field(description="How much more must be saved each month.")
    contributed_this_month_paise: int
    saved_history: list[SavedPoint] = Field(description="Every step so far, for the goal's graph.")


class TrimResponse(ResponseModel):
    category: Category
    from_paise: int
    to_paise: int
    saving_paise: int
    is_from_own_weeks: bool


class ChoiceStoryResponse(ResponseModel):
    headline: str
    gains: list[str]
    costs: list[str]
    daily_life: list[str]


class PlanChoiceResponse(BaseModel):
    choice: PlanChoice
    is_available: bool
    target_paise: int
    target_date: date
    keeps_date: bool
    trims: list[TrimResponse]
    story: ChoiceStoryResponse


class PlanBasisResponse(BaseModel):
    """The sum behind the verdict, so nobody has to take the robot's word for it."""

    income_paise: int | None
    autopays_paise: int
    daily_spend_paise: int
    everyday_monthly_paise: int
    big_purchases_monthly_paise: int
    promised_trims_paise: int
    saving_monthly_paise: int
    known_days: int
    estimated_days: int
    is_rough_guess: bool
    starter_saving_percent: int
    due_before_paise: int = Field(description="Other goals and plans paid for before this one.")


class GoalPlanResponse(BaseModel):
    goal: GoalResponse
    basis: PlanBasisResponse
    choices: list[PlanChoiceResponse] = Field(description="Empty when the goal is on track.")
    protected_categories: list[Category]
    written_by: Writer
    can_be_personalised: bool = Field(
        description="True when Gemini has not yet retold the choices for today's numbers."
    )


class PlanChoiceCreate(RequestModel):
    choice: PlanChoice


class ContributionCreate(RequestModel):
    amount_paise: PositivePaise


class EventCreate(RequestModel):
    name: Name
    event_date: date
    estimated_cost_paise: NonNegativePaise


class EventUpdate(PatchModel):
    name: Name | None = None
    event_date: date | None = None
    estimated_cost_paise: NonNegativePaise | None = None


class EventResponse(ResponseModel):
    id: UUID
    name: str
    event_date: date
    estimated_cost_paise: int
    saving_started_on: date


# Budget status


class CycleResponse(ResponseModel):
    start: date
    end: date


class CategoryStatusResponse(ResponseModel):
    category: Category
    spent_paise: int
    limit_paise: int | None
    base_limit_paise: int | None
    left_paise: int | None
    projected_paise: int


class GoalStatusResponse(ResponseModel):
    id: UUID
    name: str
    target_paise: int
    saved_paise: int
    planned_this_cycle_paise: int
    contributed_this_cycle_paise: int


class EventStatusResponse(ResponseModel):
    id: UUID
    name: str
    event_date: date
    estimated_cost_paise: int
    spent_paise: int
    set_aside_paise: int
    set_aside_this_cycle_paise: int


class OverspendResponse(ResponseModel):
    category: Category | None
    amount_paise: int


class GlidePointResponse(ResponseModel):
    day: date
    planned_left_paise: int
    actual_left_paise: int | None


class ForecastResponse(ResponseModel):
    daily_average_paise: int
    projected_left_paise: int
    runs_out_on: date | None
    is_low_confidence: bool


class BudgetStatusResponse(ResponseModel):
    cycle: CycleResponse
    counting_from: date
    days_left: int
    income_paise: int
    autopays_paise: int
    goals_paise: int
    events_paise: int
    adjustments_paise: int
    pool_paise: int
    spent_paise: int
    spent_today_paise: int
    left_paise: int
    daily_allowance_paise: int
    safe_today_paise: int
    safe_this_week_paise: int
    categories: list[CategoryStatusResponse]
    goals: list[GoalStatusResponse]
    events: list[EventStatusResponse]
    overspends: list[OverspendResponse]
    glide_path: list[GlidePointResponse]
    forecast: ForecastResponse


class HealthScoreResponse(ResponseModel):
    total: int
    budget_points: int
    pace_points: int
    habit_points: int
    goal_points: int


class UpcomingAutopayResponse(BaseModel):
    id: UUID
    name: str
    amount_paise: int
    due_on: date


class Badge(StrEnum):
    FIRST_GOAL = "first_goal"
    COMEBACK_KID = "comeback_kid"
    SUBSCRIPTION_SLAYER = "subscription_slayer"
    WEEK_STREAK = "week_streak"


class SummaryResponse(BaseModel):
    today: date
    status: BudgetStatusResponse
    health: HealthScoreResponse
    streak_days: int
    badges: list[Badge]
    next_autopay: UpcomingAutopayResponse | None
    is_survival_mode: bool


# Recovery and simulations


class AdjustmentResponse(ResponseModel):
    cycle_start: date
    target: AdjustmentTarget
    target_key: str
    amount_paise: int
    reason: str


class RecoveryPreviewResponse(ResponseModel):
    safe_today_paise: int
    daily_allowance_paise: int
    left_paise: int
    goals_paise: int


class RecoveryOptionResponse(ResponseModel):
    strategy: RecoveryStrategy
    is_available: bool
    unavailable_reason: str | None
    adjustments: list[AdjustmentResponse]
    after: RecoveryPreviewResponse | None


class RecoveryOptionsResponse(BaseModel):
    overspend: OverspendResponse
    before: RecoveryPreviewResponse
    options: list[RecoveryOptionResponse]


class RecoveryPlanCreate(RequestModel):
    strategy: RecoveryStrategy
    category: Category | None = Field(description="Null when the whole month is overdrawn.")


class RecoveryPlanResponse(BaseModel):
    id: UUID
    strategy: RecoveryStrategy
    category: Category | None
    overspend_paise: int
    cycle_start: date
    created_at: datetime
    adjustments: list[AdjustmentResponse]


class SimulationCreate(RequestModel):
    amount_paise: PositivePaise
    category: Category = Category.SHOPPING


class GoalDelayResponse(BaseModel):
    name: str
    before: date | None
    after: date | None


class SimulationResponse(BaseModel):
    verdict: Verdict
    safe_today_before_paise: int
    safe_today_after_paise: int
    daily_allowance_after_paise: int
    left_after_paise: int
    shortfall_paise: int
    goal_delays: list[GoalDelayResponse]


# Dashboard


class DayItem(BaseModel):
    label: str
    category: Category
    amount_paise: int


class DayRow(BaseModel):
    day: date
    kind: DayKind
    total_paise: int
    items: list[DayItem]
    goal_days: float | None = Field(
        description="Days this day moved the main goal closer, or further when negative."
    )


class HabitResponse(ResponseModel):
    label: str
    category: Category
    times_per_month: float
    average_paise: int
    usual_paise: int
    monthly_paise: int


class AutopilotResponse(BaseModel):
    """Money that leaves without a decision: repeated purchases and autopays."""

    habits: list[HabitResponse]
    autopays_monthly_paise: int
    autopay_count: int
    total_monthly_paise: int


class MoneyResponse(BaseModel):
    income_paise: int | None
    daily_spend_paise: int
    spending_monthly_paise: int
    autopays_monthly_paise: int
    saving_monthly_paise: int
    safe_today_paise: int | None
    left_this_month_paise: int | None
    known_days: int
    days_to_learn: int
    is_rough_guess: bool


class TrialResponse(ResponseModel):
    day: int
    total_days: int
    known_days: int
    spent_paise: int
    allowed_paise: int


class SuggestionResponse(BaseModel):
    id: UUID
    goal_id: UUID | None
    kind: SuggestionKind
    status: SuggestionStatus
    subject: str
    title: str
    reason: str
    steps: list[str]
    category: Category | None
    monthly_saving_paise: int
    amount_paise: int
    days_sooner: int
    is_new: bool
    written_by: Writer
    trial: TrialResponse | None


class SuggestionUpdate(RequestModel):
    status: Literal[SuggestionStatus.ACCEPTED, SuggestionStatus.DISMISSED, SuggestionStatus.DONE]


class WinResponse(BaseModel):
    """An idea that was settled lately."""

    title: str
    status: SuggestionStatus
    settled_on: date


class RobotMood(StrEnum):
    HAPPY = "happy"
    CURIOUS = "curious"
    WORRIED = "worried"
    CHEERING = "cheering"


class RobotNeed(StrEnum):
    """What the robot would like next, so the app can offer the right button."""

    INCOME = "income"
    GOAL = "goal"
    TODAY = "today"
    PLAN = "plan"
    NOTHING = "nothing"


class RobotResponse(BaseModel):
    mood: RobotMood
    line: str
    need: RobotNeed
    goal_id: UUID | None = None


class DashboardResponse(BaseModel):
    today: date
    money: MoneyResponse
    goals: list[GoalResponse]
    days: list[DayRow]
    is_today_filled: bool
    suggestions: list[SuggestionResponse]
    recent_wins: list[WinResponse]
    autopilot: AutopilotResponse
    robot: RobotResponse


# Talking to the robot


class MessageCreate(RequestModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    language: Language | None = None


class ExpenseDraft(BaseModel):
    amount_paise: PositivePaise | None = Field(description="Null when no amount was said.")
    category: Category
    spent_on: date
    merchant: str | None = None
    note: str | None = None
    payment_method: PaymentMethod = PaymentMethod.UPI
    confidence: float = Field(ge=0, le=1)
    is_usual_amount: bool = Field(
        default=False, description="True when the amount is what this usually costs the person."
    )


class GoalDraft(BaseModel):
    name: str
    target_paise: int | None
    target_date: date | None


class Interpreter(StrEnum):
    GEMINI = "gemini"
    OFFLINE_RULES = "offline_rules"


class MessageReply(BaseModel):
    transcript: str
    language: Language
    reply: str
    expense_drafts: list[ExpenseDraft]
    goal_draft: GoalDraft | None = None
    income_paise: int | None = None
    no_spend_day: date | None = None
    is_question: bool = Field(description="True when the assistant is waiting for an answer.")
    interpreted_by: Interpreter


class BillReading(BaseModel):
    receipt_id: UUID | None = Field(description="Set when the picture was kept in storage.")
    expense_drafts: list[ExpenseDraft]


class AiTaskResponse(BaseModel):
    """Poll `GET /ai-tasks/{id}` until the status is done or failed."""

    id: UUID
    kind: AiTaskKind
    status: AiTaskStatus
    created_at: datetime
    message: MessageReply | None = None
    bill: BillReading | None = None
    problem: str | None = None


class SpeechClipCreate(RequestModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class ReceiptLinkResponse(BaseModel):
    url: str
    expires_in_seconds: int


class FeaturesResponse(BaseModel):
    is_ai_available: bool
    push_public_key: str | None = Field(description="Null when push reminders are switched off.")


# Reminders


class PushKeys(RequestModel):
    p256dh: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    auth: Annotated[str, StringConstraints(min_length=1, max_length=100)]


class PushSubscriptionCreate(RequestModel):
    """What the browser's PushSubscription.toJSON() returns."""

    endpoint: Annotated[str, StringConstraints(pattern=r"^https://", max_length=1000)]
    keys: PushKeys


class ReminderRunResponse(BaseModel):
    sent: int
