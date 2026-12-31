"""Trips, birthdays and festivals to save up for."""

from uuid import UUID

from fastapi import APIRouter, status

from app.dependencies import CacheDep, CurrentUser, SessionDep, TodayDep
from app.schemas import EventCreate, EventResponse, EventUpdate
from app.services import plan_service

router = APIRouter(prefix="/events", tags=["Events"])


@router.get("")
async def list_events(user: CurrentUser, session: SessionDep) -> list[EventResponse]:
    events = await plan_service.list_events(session, user.id)
    return [EventResponse.model_validate(event) for event in events]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_event(
    request: EventCreate,
    user: CurrentUser,
    session: SessionDep,
    cache: CacheDep,
    today: TodayDep,
) -> EventResponse:
    event = await plan_service.create_event(session, user.id, request, today)
    await cache.mark_changed(user.id)
    return EventResponse.model_validate(event)


@router.patch("/{event_id}")
async def update_event(
    event_id: UUID,
    changes: EventUpdate,
    user: CurrentUser,
    session: SessionDep,
    cache: CacheDep,
    today: TodayDep,
) -> EventResponse:
    event = await plan_service.update_event(session, user.id, event_id, changes, today)
    await cache.mark_changed(user.id)
    return EventResponse.model_validate(event)


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_event(
    event_id: UUID, user: CurrentUser, session: SessionDep, cache: CacheDep
) -> None:
    await plan_service.delete_event(session, user.id, event_id)
    await cache.mark_changed(user.id)
