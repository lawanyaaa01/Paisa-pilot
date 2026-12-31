"""The queue of AI work, kept in PostgreSQL so nothing is lost when a server restarts.

A request is saved as a row and answered later by a worker. `SKIP LOCKED` lets many workers
share the table without ever taking the same row.
"""

import asyncio
import contextlib
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import undefer

from app.config import Settings
from app.errors import ConflictError
from app.models import AiTask, AiTaskKind, AiTaskStatus
from app.services.gemini_client import MediaInput

# A worker that stopped without a word is assumed gone this long after its last possible answer.
STALE_MARGIN = timedelta(minutes=1)
# Answers nobody opened are cleared away after this long.
KEEP_ANSWERS_FOR = timedelta(days=3)
OPEN_STATUSES = (AiTaskStatus.QUEUED, AiTaskStatus.RUNNING)


class AiQueue:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], settings: Settings) -> None:
        self._sessions = sessions
        self._stale_after = timedelta(seconds=settings.gemini_give_up_after_seconds) + STALE_MARGIN
        self._work_waiting = asyncio.Event()

    async def add(
        self,
        session: AsyncSession,
        user_id: UUID,
        kind: AiTaskKind,
        request: dict[str, Any],
        attachment: MediaInput | None = None,
    ) -> AiTask:
        await session.execute(
            delete(AiTask).where(
                AiTask.user_id == user_id,
                AiTask.finished_at < datetime.now(UTC) - KEEP_ANSWERS_FOR,
            )
        )
        task = AiTask(
            user_id=user_id,
            kind=kind,
            status=AiTaskStatus.QUEUED,
            request=request,
            attachment=attachment.data if attachment else None,
            attachment_type=attachment.mime_type if attachment else None,
        )
        session.add(task)
        await session.commit()
        self.nudge()
        return task

    async def add_once(
        self, session: AsyncSession, user_id: UUID, kind: AiTaskKind, request: dict[str, Any]
    ) -> AiTask:
        """Return the task already waiting for the same thing instead of adding a second one."""
        waiting: AiTask | None = await session.scalar(
            select(AiTask).where(
                AiTask.user_id == user_id,
                AiTask.kind == kind,
                AiTask.request == request,
                AiTask.status.in_(OPEN_STATUSES),
            )
        )
        return waiting or await self.add(session, user_id, kind, request)

    def nudge(self) -> None:
        """Tell the worker in this process to look for work."""
        self._work_waiting.set()

    async def wait_for_work(self, longest_seconds: float | None) -> None:
        """Sleep until nudged. With no time limit an idle database is left to sleep too."""
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(longest_seconds):
                await self._work_waiting.wait()

    async def claim_next(self) -> AiTask | None:
        # Cleared before looking, so a task added during the search is never missed.
        self._work_waiting.clear()
        now = datetime.now(UTC)
        async with self._sessions.begin() as session:
            task: AiTask | None = await session.scalar(
                select(AiTask)
                .options(undefer(AiTask.attachment))
                .where(
                    or_(
                        AiTask.status == AiTaskStatus.QUEUED,
                        (AiTask.status == AiTaskStatus.RUNNING)
                        & (AiTask.started_at < now - self._stale_after),
                    )
                )
                .order_by(AiTask.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if task is not None:
                task.status = AiTaskStatus.RUNNING
                task.started_at = now
                task.attempts += 1
            return task

    async def finish(self, task: AiTask, result: BaseModel) -> None:
        """The recording or bill is wiped here: it is only kept until it has been read."""
        await self._close(
            task,
            status=AiTaskStatus.DONE,
            result=result.model_dump(mode="json"),
            attachment=None,
        )

    async def fail(self, task: AiTask, problem: str) -> None:
        """The attachment stays, so trying again does not mean recording again."""
        await self._close(task, status=AiTaskStatus.FAILED, problem=problem)

    async def try_again(self, session: AsyncSession, task: AiTask) -> None:
        if task.status is not AiTaskStatus.FAILED:
            raise ConflictError("Only a request that failed can be tried again.")
        task.status = AiTaskStatus.QUEUED
        task.problem = None
        task.finished_at = None
        await session.commit()
        self.nudge()

    async def discard(self, task: AiTask) -> None:
        """For tasks that write their answer elsewhere, so nobody needs to read the row."""
        async with self._sessions.begin() as session:
            await session.execute(delete(AiTask).where(AiTask.id == task.id))

    async def put_back(self, task: AiTask) -> None:
        """The server is stopping, so let the next one start this task again."""
        async with self._sessions.begin() as session:
            await session.execute(
                update(AiTask)
                .where(AiTask.id == task.id, AiTask.status == AiTaskStatus.RUNNING)
                .values(status=AiTaskStatus.QUEUED)
            )

    async def _close(self, task: AiTask, **values: Any) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                update(AiTask)
                .where(AiTask.id == task.id)
                .values(finished_at=datetime.now(UTC), **values)
            )
