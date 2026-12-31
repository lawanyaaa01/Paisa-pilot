"""End-of-day reminders in the browser."""

import secrets
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import delete

from app.dependencies import CurrentUser, SessionDep, SettingsDep, bearer_scheme
from app.errors import AuthenticationError
from app.models import PushSubscription
from app.schemas import PushSubscriptionCreate, ReminderRunResponse
from app.services import reminder_service

router = APIRouter(tags=["Reminders"])


@router.post("/push-subscriptions", status_code=status.HTTP_204_NO_CONTENT)
async def add_push_subscription(
    request: PushSubscriptionCreate, user: CurrentUser, session: SessionDep
) -> None:
    await reminder_service.add_subscription(session, user.id, request)


@router.delete("/push-subscriptions", status_code=status.HTTP_204_NO_CONTENT)
async def delete_push_subscription(
    endpoint: Annotated[str, Query(max_length=1000)], user: CurrentUser, session: SessionDep
) -> None:
    await session.execute(
        delete(PushSubscription).where(
            PushSubscription.user_id == user.id, PushSubscription.endpoint == endpoint
        )
    )
    await session.commit()


@router.post("/reminder-runs", summary="For an outside timer, using CRON_SECRET")
async def run_reminders(
    session: SessionDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> ReminderRunResponse:
    """Wakes a sleeping server and sends whatever is due. Calling it twice sends nothing extra."""
    given = credentials.credentials if credentials else ""
    expected = settings.cron_secret.get_secret_value() if settings.cron_secret else ""
    if not expected or not secrets.compare_digest(given.encode(), expected.encode()):
        raise AuthenticationError("This address is only for the reminder timer.")
    now = datetime.now(settings.zone)
    return ReminderRunResponse(
        sent=await reminder_service.send_due_reminders(session, settings, now)
    )
