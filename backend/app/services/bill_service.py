"""Reads a bill, ticket or statement with Gemini and returns drafts to confirm."""

import logging
from datetime import date
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.errors import ServiceUnavailableError
from app.models import Category, Receipt
from app.prompts import READ_RECEIPT, load_prompt
from app.schemas import BillReading, ExpenseDraft
from app.services.gemini_client import GeminiClient, MediaInput
from app.services.money import MAX_AMOUNT_PAISE, rupees_to_paise
from app.services.object_storage import ObjectStorage

logger = logging.getLogger(__name__)

MAX_DRAFTS = 50


class PrintedExpense(BaseModel):
    amount_rupees: float | None
    category: Category
    merchant: str | None
    note: str
    spent_on: str | None
    confidence: float = Field(ge=0, le=1)


class PrintedExpenses(BaseModel):
    expenses: list[PrintedExpense]


async def read_bill(
    sessions: async_sessionmaker[AsyncSession],
    gemini: GeminiClient,
    storage: ObjectStorage,
    user_id: UUID,
    file: MediaInput,
    today: date,
) -> BillReading:
    printed = await gemini.generate(
        load_prompt(READ_RECEIPT), f"Today is {today:%d %B %Y}.", PrintedExpenses, file
    )
    drafts = _to_drafts(printed.expenses[:MAX_DRAFTS], today)
    receipt_id = None
    if drafts and storage.is_configured:
        try:
            receipt_id = await _keep_file(sessions, storage, user_id, file)
        except ServiceUnavailableError:
            logger.warning("the bill was read but its picture could not be stored")
    return BillReading(receipt_id=receipt_id, expense_drafts=drafts)


async def _keep_file(
    sessions: async_sessionmaker[AsyncSession],
    storage: ObjectStorage,
    user_id: UUID,
    file: MediaInput,
) -> UUID:
    receipt = Receipt(
        id=uuid4(),
        user_id=user_id,
        object_key=f"receipts/{user_id}/{uuid4()}",
        content_type=file.mime_type,
        size_bytes=len(file.data),
    )
    await storage.save(receipt.object_key, file.data, file.mime_type)
    async with sessions.begin() as session:
        session.add(receipt)
    return receipt.id


async def list_object_keys(session: AsyncSession, user_id: UUID) -> list[str]:
    keys = await session.scalars(select(Receipt.object_key).where(Receipt.user_id == user_id))
    return list(keys)


def _to_drafts(expenses: list[PrintedExpense], today: date) -> list[ExpenseDraft]:
    drafts = []
    for expense in expenses:
        if expense.amount_rupees is None:
            continue
        amount_paise = rupees_to_paise(expense.amount_rupees)
        if not 0 < amount_paise <= MAX_AMOUNT_PAISE:
            continue
        drafts.append(
            ExpenseDraft(
                amount_paise=amount_paise,
                category=expense.category,
                spent_on=_parse_past_date(expense.spent_on, today),
                merchant=(expense.merchant or "").strip()[:80] or None,
                note=expense.note.strip()[:200] or None,
                confidence=expense.confidence,
            )
        )
    return drafts


def _parse_past_date(printed_date: str | None, today: date) -> date:
    """Fall back to today when the date is missing, unreadable or in the future."""
    try:
        return min(date.fromisoformat(printed_date or ""), today)
    except ValueError:
        return today
