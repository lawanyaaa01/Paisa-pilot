"""What the app is told about a request that Gemini is working on."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AiTask, AiTaskKind
from app.schemas import AiTaskResponse, BillReading, MessageReply

FOR_THE_PERSON = (AiTaskKind.MESSAGE, AiTaskKind.VOICE, AiTaskKind.BILL)


async def list_tasks(session: AsyncSession, user_id: UUID) -> list[AiTaskResponse]:
    """Everything still being worked on, and answers the person has not dealt with yet."""
    tasks = await session.scalars(
        select(AiTask)
        .where(AiTask.user_id == user_id, AiTask.kind.in_(FOR_THE_PERSON))
        .order_by(AiTask.created_at)
    )
    return [describe_task(task) for task in tasks]


def describe_task(task: AiTask) -> AiTaskResponse:
    is_bill = task.kind is AiTaskKind.BILL
    return AiTaskResponse(
        id=task.id,
        kind=task.kind,
        status=task.status,
        created_at=task.created_at,
        message=MessageReply.model_validate(task.result) if task.result and not is_bill else None,
        bill=BillReading.model_validate(task.result) if task.result and is_bill else None,
        problem=task.problem,
    )
