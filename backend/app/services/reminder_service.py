"""The end-of-day reminder, sent to the person's browser even when the app is closed."""

import asyncio
import json
import logging
from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from fastapi.concurrency import run_in_threadpool
from pywebpush import WebPushException, webpush
from requests import RequestException
from sqlalchemy import delete, exists, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.models import Expense, NoSpendDay, PushSubscription, User
from app.schemas import PushSubscriptionCreate
from app.services.replies import say

logger = logging.getLogger(__name__)

PUSH_TIMEOUT_SECONDS = 10
SECONDS_PER_HOUR = 60 * 60
SUBSCRIPTION_GONE = (404, 410)


async def add_subscription(
    session: AsyncSession, user_id: UUID, request: PushSubscriptionCreate
) -> None:
    """A shared computer reminds whoever switched reminders on last."""
    values = {
        "user_id": user_id,
        "public_key": request.keys.p256dh,
        "auth_secret": request.keys.auth,
    }
    await session.execute(
        insert(PushSubscription)
        .values(endpoint=request.endpoint, **values)
        .on_conflict_do_update(index_elements=["endpoint"], set_=values)
    )
    await session.commit()


async def send_due_reminders(session: AsyncSession, settings: Settings, now: datetime) -> int:
    """Remind everyone whose hour has come and whose day is still blank. Safe to run again."""
    if not settings.is_push_configured:
        return 0
    today = now.date()
    due = or_(User.last_reminded_on.is_(None), User.last_reminded_on < today)
    users = (
        await session.scalars(
            # Marked first, so two servers running this together never remind anyone twice.
            update(User)
            .where(
                due,
                User.reminder_hour <= now.hour,
                exists().where(PushSubscription.user_id == User.id),
                ~exists().where(Expense.user_id == User.id, Expense.spent_on == today),
                ~exists().where(NoSpendDay.user_id == User.id, NoSpendDay.day == today),
            )
            .values(last_reminded_on=today)
            .returning(User)
        )
    ).all()
    await session.commit()

    sent = 0
    for user in users:
        subscriptions = (
            await session.scalars(
                select(PushSubscription).where(PushSubscription.user_id == user.id)
            )
        ).all()
        sent += await _remind(session, settings, user, subscriptions)
    return sent


async def _remind(
    session: AsyncSession,
    settings: Settings,
    user: User,
    subscriptions: Sequence[PushSubscription],
) -> int:
    message = json.dumps(
        {
            "title": say("reminder_title", user.language, name=user.display_name.split()[0]),
            "body": say("reminder_body", user.language),
        },
        ensure_ascii=False,
    )
    results = await asyncio.gather(
        *(run_in_threadpool(_push, settings, item, message) for item in subscriptions)
    )
    gone = [item.id for item, code in zip(subscriptions, results, strict=True) if _is_gone(code)]
    if gone:
        await session.execute(delete(PushSubscription).where(PushSubscription.id.in_(gone)))
        await session.commit()
    return sum(1 for code in results if code is None)


def _is_gone(status_code: int | None) -> bool:
    return status_code in SUBSCRIPTION_GONE


def _push(settings: Settings, subscription: PushSubscription, message: str) -> int | None:
    """None when it was sent, otherwise the status code, or 0 when nothing answered."""
    secret = settings.vapid_private_key
    try:
        webpush(
            subscription_info={
                "endpoint": subscription.endpoint,
                "keys": {"p256dh": subscription.public_key, "auth": subscription.auth_secret},
            },
            data=message,
            vapid_private_key=secret.get_secret_value() if secret else None,
            vapid_claims={"sub": settings.vapid_contact},
            timeout=PUSH_TIMEOUT_SECONDS,
            ttl=SECONDS_PER_HOUR,
        )
    except WebPushException as error:
        code = error.response.status_code if error.response is not None else 0
        logger.warning("a reminder was refused", extra={"status": code})
        return code
    except RequestException:
        logger.warning("the push service could not be reached")
        return 0
    return None


async def remind_every_hour(sessions: async_sessionmaker[AsyncSession], settings: Settings) -> None:
    """Runs beside the API. Once an hour is enough, because reminders are set by the hour."""
    while True:
        now = datetime.now(settings.zone)
        try:
            async with sessions() as session:
                await send_due_reminders(session, settings, now)
        except (SQLAlchemyError, OSError):
            logger.warning("reminders could not be checked, trying again next hour")
        await asyncio.sleep(SECONDS_PER_HOUR - now.minute * 60 - now.second)
