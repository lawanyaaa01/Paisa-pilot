"""The conversation: understand a message, let the engine work out the facts, reply."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.cache import Cache, hash_key
from app.errors import ConflictError
from app.models import Category, Language, User
from app.prompts import UNDERSTAND_MESSAGE, load_prompt
from app.schemas import ExpenseDraft, GoalDraft, Interpreter, MessageReply
from app.services.budget_engine import BudgetStatus, Snapshot, calculate
from app.services.budget_health import Verdict, simulate_purchase
from app.services.document_store import DocumentStore
from app.services.finance_service import Finances, load_finances
from app.services.gemini_client import AiUnavailableError, GeminiClient, MediaInput
from app.services.goal_planner import goal_delays
from app.services.interpretation import Intent, Interpretation, SpokenExpense, SpokenGoal
from app.services.money import MAX_AMOUNT_PAISE, format_rupees, rupees_to_paise
from app.services.offline_parser import parse_offline
from app.services.pay_cycle import next_payment_date
from app.services.replies import CATEGORY_NAMES, say, say_date
from app.services.spending_history import normalise_label, usual_amounts

logger = logging.getLogger(__name__)

PHRASE_CACHE_SECONDS = 24 * 60 * 60


@dataclass(frozen=True, slots=True)
class Reply:
    text: str
    is_question: bool = False
    expense_drafts: list[ExpenseDraft] = field(default_factory=list)
    goal_draft: GoalDraft | None = None
    income_paise: int | None = None
    no_spend_day: date | None = None


class AssistantService:
    """Runs in the background worker, so it opens a session only when it needs the database."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        gemini: GeminiClient,
        documents: DocumentStore,
        cache: Cache,
        today: date,
        quick_seconds: int,
    ) -> None:
        self._sessions = sessions
        self._gemini = gemini
        self._documents = documents
        self._cache = cache
        self._today = today
        self._quick_seconds = quick_seconds

    async def answer_text(
        self, user: User, text: str, language: Language, *, is_ai_allowed: bool
    ) -> MessageReply:
        question = await self._documents.open_question(user.id)
        learned = await self._documents.learned_categories(user.id)
        interpreted_by = Interpreter.GEMINI
        try:
            if not is_ai_allowed:
                raise AiUnavailableError("Daily limit reached")
            interpretation = await self._interpret_text(user, text, language, question, learned)
        except AiUnavailableError:
            logger.info("using the offline parser")
            interpreted_by = Interpreter.OFFLINE_RULES
            combined = f"{question['said']} {text}" if question else text
            interpretation = parse_offline(combined, language, learned)
        return await self._reply(user, interpretation, interpreted_by)

    async def answer_voice(self, user: User, audio: MediaInput, language: Language) -> MessageReply:
        question = await self._documents.open_question(user.id)
        learned = await self._documents.learned_categories(user.id)
        request = self._describe_request(
            "The message is the attached audio.", language, question, learned
        )
        interpretation = await self._gemini.generate(
            load_prompt(UNDERSTAND_MESSAGE), request, Interpretation, audio
        )
        return await self._reply(user, interpretation, Interpreter.GEMINI)

    async def _interpret_text(
        self,
        user: User,
        text: str,
        language: Language,
        question: Mapping[str, str] | None,
        learned: Mapping[str, Category],
    ) -> Interpretation:
        """Repeated phrases such as "metro 40" are answered from the cache to save quota."""
        request = self._describe_request(f"Message: {text}", language, question, learned)
        cache_key = f"phrase:{user.id}:{hash_key(UNDERSTAND_MESSAGE, request.lower())}"
        cached = await self._cache.get_json(cache_key)
        if cached is not None:
            return Interpretation.model_validate(cached)
        interpretation = await self._gemini.generate(
            load_prompt(UNDERSTAND_MESSAGE),
            request,
            Interpretation,
            give_up_after_seconds=self._quick_seconds,
        )
        await self._cache.set_json(
            cache_key, interpretation.model_dump(mode="json"), PHRASE_CACHE_SECONDS
        )
        return interpretation

    def _describe_request(
        self,
        message: str,
        language: Language,
        question: Mapping[str, str] | None,
        learned: Mapping[str, Category],
    ) -> str:
        lines = [
            f"Today is {self._today:%A, %d %B %Y}.",
            f"The person usually speaks: {language.value}.",
        ]
        if learned:
            corrections = "; ".join(f"{phrase} = {item.value}" for phrase, item in learned.items())
            lines.append(f"Past corrections by this person: {corrections}.")
        if question:
            lines.append(f"Earlier message: {question['said']}")
            lines.append(f"Question the assistant just asked: {question['reply']}")
        lines.append(message)
        return "\n".join(lines)

    async def _reply(
        self, user: User, interpretation: Interpretation, interpreted_by: Interpreter
    ) -> MessageReply:
        reply = await self._work_out_reply(user, interpretation)
        await self._documents.add_turn(
            user.id, interpretation.transcript, reply.text, reply.is_question
        )
        return MessageReply(
            transcript=interpretation.transcript,
            language=interpretation.language,
            reply=reply.text,
            expense_drafts=reply.expense_drafts,
            goal_draft=reply.goal_draft,
            income_paise=reply.income_paise,
            no_spend_day=reply.no_spend_day,
            is_question=reply.is_question,
            interpreted_by=interpreted_by,
        )

    async def _work_out_reply(self, user: User, interpretation: Interpretation) -> Reply:
        language = interpretation.language
        if not interpretation.transcript.strip():
            return Reply(say("nothing_heard", language))
        match interpretation.intent:
            case Intent.LOG_EXPENSES:
                drafts = self._drafts(interpretation.expenses, await self._usual_amounts(user))
                return self._confirm_expenses(language, drafts)
            case Intent.LOG_NO_SPEND:
                days_ago = interpretation.days_ago_without_spending or 0
                return Reply(
                    say("confirm_no_spend", language),
                    no_spend_day=self._today - timedelta(days=days_ago),
                )
            case Intent.SET_GOAL if interpretation.goal is not None:
                goal = self._goal_draft(interpretation.goal)
                return Reply(say("check_goal", language, name=goal.name), goal_draft=goal)
            case Intent.SET_INCOME if _is_valid_amount(interpretation.income_rupees):
                income = rupees_to_paise(interpretation.income_rupees or 0)
                return Reply(
                    say("confirm_income", language, amount=format_rupees(income)),
                    income_paise=income,
                )
            case Intent.UNKNOWN | Intent.SET_GOAL | Intent.SET_INCOME:
                return Reply(say("unknown", language))
            case _:
                return await self._answer_question(user, interpretation)

    async def _usual_amounts(self, user: User) -> dict[str, int]:
        async with self._sessions() as session:
            finances = await load_finances(session, user, self._today)
        return usual_amounts(finances.expenses)

    def _drafts(
        self, expenses: list[SpokenExpense], usual: Mapping[str, int]
    ) -> list[ExpenseDraft]:
        """An amount nobody said is filled in only from what this person usually pays."""
        drafts = []
        for expense in expenses:
            merchant = (expense.merchant or "").strip()[:80] or None
            note = expense.note.strip()[:200] or None
            said = expense.amount_rupees
            amount = rupees_to_paise(said) if said is not None and _is_valid_amount(said) else None
            usual_amount = usual.get(normalise_label(merchant)) or usual.get(normalise_label(note))
            drafts.append(
                ExpenseDraft(
                    amount_paise=amount or usual_amount,
                    category=expense.category,
                    spent_on=self._today - timedelta(days=expense.days_ago),
                    merchant=merchant,
                    note=note,
                    payment_method=expense.payment_method,
                    confidence=expense.confidence,
                    is_usual_amount=amount is None and usual_amount is not None,
                )
            )
        return drafts

    def _confirm_expenses(self, language: Language, drafts: list[ExpenseDraft]) -> Reply:
        if not drafts:
            return Reply(say("ask_amount", language), is_question=True)
        missing = next((draft for draft in drafts if draft.amount_paise is None), None)
        if missing is not None:
            item = missing.note or missing.merchant
            question = say("ask_amount_for", language, item=item) if item else None
            return Reply(
                question or say("ask_amount", language), is_question=True, expense_drafts=drafts
            )
        items = ", ".join(
            f"{format_rupees(draft.amount_paise or 0)} "
            f"{draft.note or CATEGORY_NAMES[draft.category][language]}"
            for draft in drafts
        )
        return Reply(say("confirm_expenses", language, items=items), expense_drafts=drafts)

    def _goal_draft(self, goal: SpokenGoal) -> GoalDraft:
        amount = goal.amount_rupees
        try:
            target_date = date.fromisoformat(goal.target_date or "")
        except ValueError:
            target_date = None
        return GoalDraft(
            name=goal.name.strip()[:80],
            target_paise=(
                rupees_to_paise(amount) if amount is not None and _is_valid_amount(amount) else None
            ),
            target_date=target_date if target_date and target_date > self._today else None,
        )

    async def _answer_question(self, user: User, interpretation: Interpretation) -> Reply:
        language = interpretation.language
        async with self._sessions() as session:
            finances = await load_finances(session, user, self._today)
        try:
            snapshot = finances.snapshot()
        except ConflictError:
            return Reply(say("income_missing", language))
        status = calculate(snapshot)

        match interpretation.intent:
            case Intent.ASK_AFFORDABILITY:
                return self._answer_affordability(finances, snapshot, interpretation)
            case Intent.ASK_FORECAST:
                return self._answer_forecast(status, language)
            case Intent.ASK_GOALS:
                return self._answer_goals(finances, language)
            case Intent.ASK_AUTOPAYS:
                return self._answer_autopays(snapshot, status, language)
            case _:
                return self._answer_balance(status, language)

    def _answer_balance(self, status: BudgetStatus, language: Language) -> Reply:
        if status.left_paise < 0:
            return Reply(say("overdrawn", language, amount=format_rupees(-status.left_paise)))
        return Reply(
            say(
                "balance",
                language,
                today=format_rupees(status.safe_today_paise),
                week=format_rupees(status.safe_this_week_paise),
                left=format_rupees(status.left_paise),
                date=say_date(status.cycle.end, language),
            )
        )

    def _answer_affordability(
        self, finances: Finances, snapshot: Snapshot, interpretation: Interpretation
    ) -> Reply:
        language = interpretation.language
        price = interpretation.purchase_amount_rupees
        if price is None or not _is_valid_amount(price):
            return Reply(say("ask_price", language), is_question=True)

        amount = rupees_to_paise(price)
        category = interpretation.purchase_category or Category.SHOPPING
        simulation = simulate_purchase(snapshot, amount, category)
        if simulation.verdict is Verdict.COMFORTABLE:
            answer = say(
                "affordable",
                language,
                amount=format_rupees(amount),
                today=format_rupees(simulation.after.safe_today_paise),
            )
        elif simulation.verdict is Verdict.TIGHT:
            answer = say(
                "affordable_but_tight",
                language,
                daily=format_rupees(simulation.next_days_allowance_paise),
                date=say_date(simulation.after.cycle.end, language),
            )
        else:
            answer = say(
                "not_affordable", language, shortfall=format_rupees(simulation.shortfall_paise)
            )
        delays = [
            say(
                "goal_moves_back",
                language,
                name=change.name,
                days=(change.after - change.before).days,
            )
            for change in goal_delays(finances.plan_input, amount)
            if change.after and change.before
        ]
        return Reply(" ".join([answer, *delays]))

    def _answer_forecast(self, status: BudgetStatus, language: Language) -> Reply:
        forecast = status.forecast
        if forecast.is_low_confidence:
            return Reply(say("forecast_too_early", language))
        if forecast.runs_out_on is not None:
            return Reply(
                say("forecast_runs_out", language, date=say_date(forecast.runs_out_on, language))
            )
        return Reply(
            say(
                "forecast_lasts",
                language,
                left=format_rupees(forecast.projected_left_paise),
                date=say_date(status.cycle.end, language),
            )
        )

    def _answer_goals(self, finances: Finances, language: Language) -> Reply:
        if not finances.plan.outlooks:
            return Reply(say("no_goals", language))
        sentences = []
        for outlook in finances.plan.outlooks:
            goal = outlook.goal
            values = {
                "name": goal.name,
                "saved": format_rupees(goal.saved_paise),
                "target": format_rupees(goal.target_paise),
            }
            if outlook.expected_on is None:
                sentences.append(say("goal_without_date", language, **values))
            else:
                finish = f"{say_date(outlook.expected_on, language)} {outlook.expected_on.year}"
                sentences.append(say("goal_with_date", language, **values, date=finish))
        return Reply(" ".join(sentences))

    def _answer_autopays(
        self, snapshot: Snapshot, status: BudgetStatus, language: Language
    ) -> Reply:
        upcoming = [
            (next_payment_date(item.first_due_on, item.frequency, self._today), item)
            for item in snapshot.autopays
            if item.cancelled_on is None
        ]
        if not upcoming:
            return Reply(say("no_autopays", language))
        due_on, autopay = min(upcoming, key=lambda pair: pair[0])
        return Reply(
            say(
                "next_autopay",
                language,
                name=autopay.name,
                amount=format_rupees(autopay.amount_paise),
                date=say_date(due_on, language),
                total=format_rupees(status.autopays_paise),
            )
        )


def _is_valid_amount(rupees: float | None) -> bool:
    return rupees is not None and 0 < rupees_to_paise(rupees) <= MAX_AMOUNT_PAISE
