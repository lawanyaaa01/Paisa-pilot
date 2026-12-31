"""Subscriptions, EMIs, SIPs and rent."""

from uuid import UUID

from fastapi import APIRouter, status

from app.dependencies import CacheDep, CurrentUser, SessionDep, TodayDep
from app.schemas import AutopayCreate, AutopayResponse, AutopayUpdate
from app.services import plan_service

router = APIRouter(prefix="/autopays", tags=["Autopays"])


@router.get("")
async def list_autopays(
    user: CurrentUser, session: SessionDep, today: TodayDep
) -> list[AutopayResponse]:
    autopays = await plan_service.list_autopays(session, user.id)
    return [plan_service.describe_autopay(autopay, today) for autopay in autopays]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_autopay(
    request: AutopayCreate,
    user: CurrentUser,
    session: SessionDep,
    cache: CacheDep,
    today: TodayDep,
) -> AutopayResponse:
    autopay = await plan_service.create_autopay(session, user.id, request)
    await cache.mark_changed(user.id)
    return plan_service.describe_autopay(autopay, today)


@router.patch("/{autopay_id}")
async def update_autopay(
    autopay_id: UUID,
    changes: AutopayUpdate,
    user: CurrentUser,
    session: SessionDep,
    cache: CacheDep,
    today: TodayDep,
) -> AutopayResponse:
    autopay = await plan_service.update_autopay(session, user.id, autopay_id, changes, today)
    await cache.mark_changed(user.id)
    return plan_service.describe_autopay(autopay, today)


@router.delete("/{autopay_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_autopay(
    autopay_id: UUID, user: CurrentUser, session: SessionDep, cache: CacheDep
) -> None:
    await plan_service.delete_autopay(session, user.id, autopay_id)
    await cache.mark_changed(user.id)
