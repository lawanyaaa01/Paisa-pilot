"""Tell the robot about your day in Hindi, Marathi or English: typed, spoken or as a bill.

Every request is answered with 202 and a task straight away. Gemini works on it in the
background, so a slow model never makes a request time out.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile, status

from app.dependencies import (
    CurrentUser,
    ResourcesDep,
    SessionDep,
    SettingsDep,
    TodayDep,
    limit_per_user,
    read_upload,
)
from app.errors import RateLimitedError, ServiceUnavailableError
from app.models import AiTask, AiTaskKind, Language, Receipt, User
from app.resources import Resources
from app.schemas import (
    AiTaskResponse,
    FeaturesResponse,
    MessageCreate,
    ReceiptLinkResponse,
    SpeechClipCreate,
)
from app.services.ai_task_service import describe_task, list_tasks
from app.services.file_validation import validate_audio, validate_receipt
from app.services.gemini_client import AiUnavailableError
from app.services.object_storage import LINK_SECONDS
from app.services.records import get_owned

router = APIRouter(tags=["Robot"])

ONE_MINUTE = 60
ONE_HOUR = 60 * 60
ONE_DAY = 24 * ONE_HOUR
NO_GEMINI = "This needs a Gemini key on the server. You can still type things in."


async def _count_ai_use(user: User, resources: Resources, daily_limit: int) -> None:
    await resources.rate_limiter.check("gemini", str(user.id), daily_limit, ONE_DAY)


@router.get("/features", summary="Which optional features this server has switched on")
async def read_features(
    _: CurrentUser, resources: ResourcesDep, settings: SettingsDep
) -> FeaturesResponse:
    return FeaturesResponse(
        is_ai_available=resources.gemini.is_configured,
        push_public_key=settings.vapid_public_key if settings.is_push_configured else None,
    )


@router.post(
    "/messages",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(limit_per_user("messages", 20, ONE_MINUTE))],
)
async def send_message(
    request: MessageCreate,
    user: CurrentUser,
    session: SessionDep,
    resources: ResourcesDep,
    settings: SettingsDep,
    today: TodayDep,
) -> AiTaskResponse:
    """Understand typed text. The answer holds drafts to confirm; nothing is saved yet."""
    try:
        await _count_ai_use(user, resources, settings.gemini_daily_requests_per_user)
        is_ai_allowed = True
    except RateLimitedError:
        is_ai_allowed = False
    task = await resources.ai_queue.add(
        session,
        user.id,
        AiTaskKind.MESSAGE,
        {
            "text": request.text,
            "language": (request.language or user.language).value,
            "today": today.isoformat(),
            "is_ai_allowed": is_ai_allowed,
        },
    )
    return describe_task(task)


@router.post(
    "/voice-messages",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(limit_per_user("voice", 10, ONE_MINUTE))],
)
async def send_voice_message(
    user: CurrentUser,
    session: SessionDep,
    resources: ResourcesDep,
    settings: SettingsDep,
    today: TodayDep,
    file: Annotated[UploadFile, File(description="WebM, Ogg, M4A or WAV, up to 4 MB")],
    language: Annotated[Language | None, Form()] = None,
) -> AiTaskResponse:
    """Understand speech. The recording is wiped as soon as it has been understood."""
    if not resources.gemini.is_configured:
        raise ServiceUnavailableError(NO_GEMINI)
    audio = validate_audio(await read_upload(file, settings.max_audio_bytes))
    await _count_ai_use(user, resources, settings.gemini_daily_requests_per_user)
    task = await resources.ai_queue.add(
        session,
        user.id,
        AiTaskKind.VOICE,
        {"language": (language or user.language).value, "today": today.isoformat()},
        audio,
    )
    return describe_task(task)


@router.post(
    "/receipts",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(limit_per_user("receipts", 30, ONE_HOUR))],
)
async def upload_receipt(
    user: CurrentUser,
    session: SessionDep,
    resources: ResourcesDep,
    settings: SettingsDep,
    today: TodayDep,
    file: Annotated[UploadFile, File(description="JPG, PNG, WebP or PDF, up to 4 MB")],
) -> AiTaskResponse:
    """Read a bill, ticket or statement into drafts to confirm."""
    if not resources.gemini.is_configured:
        raise ServiceUnavailableError(NO_GEMINI)
    bill = validate_receipt(await read_upload(file, settings.max_receipt_bytes))
    await _count_ai_use(user, resources, settings.gemini_daily_requests_per_user)
    task = await resources.ai_queue.add(
        session, user.id, AiTaskKind.BILL, {"today": today.isoformat()}, bill
    )
    return describe_task(task)


@router.get("/receipts/{receipt_id}")
async def read_receipt_link(
    receipt_id: UUID, user: CurrentUser, session: SessionDep, resources: ResourcesDep
) -> ReceiptLinkResponse:
    receipt = await get_owned(session, Receipt, receipt_id, user.id)
    return ReceiptLinkResponse(
        url=await resources.storage.signed_link(receipt.object_key),
        expires_in_seconds=LINK_SECONDS,
    )


@router.get("/ai-tasks", summary="Requests being worked on, and answers not dealt with yet")
async def list_ai_tasks(user: CurrentUser, session: SessionDep) -> list[AiTaskResponse]:
    return await list_tasks(session, user.id)


@router.get("/ai-tasks/{task_id}")
async def read_ai_task(
    task_id: UUID, user: CurrentUser, session: SessionDep, resources: ResourcesDep
) -> AiTaskResponse:
    task = await get_owned(session, AiTask, task_id, user.id)
    if task.result is None:
        # Wakes the worker in case the server that took this task stopped halfway.
        resources.ai_queue.nudge()
    return describe_task(task)


@router.post("/ai-tasks/{task_id}/retries", status_code=status.HTTP_202_ACCEPTED)
async def retry_ai_task(
    task_id: UUID, user: CurrentUser, session: SessionDep, resources: ResourcesDep
) -> AiTaskResponse:
    """Try a failed request again with the same recording or bill."""
    task = await get_owned(session, AiTask, task_id, user.id)
    await resources.ai_queue.try_again(session, task)
    return describe_task(task)


@router.delete("/ai-tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_ai_task(task_id: UUID, user: CurrentUser, session: SessionDep) -> None:
    """The person has saved or dismissed the answer."""
    await session.delete(await get_owned(session, AiTask, task_id, user.id))
    await session.commit()


@router.post(
    "/speech-clips",
    response_class=Response,
    responses={200: {"content": {"audio/wav": {}}, "description": "The text read aloud"}},
    dependencies=[Depends(limit_per_user("speech", 10, ONE_MINUTE))],
)
async def create_speech_clip(
    request: SpeechClipCreate,
    user: CurrentUser,
    resources: ResourcesDep,
    settings: SettingsDep,
) -> Response:
    """For devices without a built-in Hindi or Marathi voice."""
    await _count_ai_use(user, resources, settings.gemini_daily_requests_per_user)
    try:
        audio = await resources.gemini.speak(request.text)
    except AiUnavailableError as error:
        raise ServiceUnavailableError("Spoken replies are not available right now.") from error
    return Response(audio, media_type="audio/wav")
