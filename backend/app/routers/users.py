"""The logged-in person's own profile."""

from fastapi import APIRouter, status

from app.dependencies import CacheDep, CurrentUser, ResourcesDep, SessionDep, TodayDep
from app.schemas import UserResponse, UserUpdate
from app.services import account_service
from app.services.bill_service import list_object_keys

router = APIRouter(prefix="/users/me", tags=["Users"])


@router.get("")
async def read_profile(user: CurrentUser) -> UserResponse:
    return UserResponse.model_validate(user)


@router.patch("")
async def update_profile(
    changes: UserUpdate, user: CurrentUser, session: SessionDep, cache: CacheDep, today: TodayDep
) -> UserResponse:
    updated = await account_service.update_user(session, user, changes, today)
    await cache.mark_changed(user.id)
    return UserResponse.model_validate(updated)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(user: CurrentUser, session: SessionDep, resources: ResourcesDep) -> None:
    """Deletes files and conversations first, so a failure never strands them ownerless."""
    await resources.storage.delete(await list_object_keys(session, user.id))
    await resources.documents.delete_user_data(user.id)
    await account_service.delete_user(session, user)
