"""The background worker: answers AI requests waiting in PostgreSQL, however slow Gemini is.

By default it runs inside the API process, so there is nothing extra to start. To run it on
its own, set RUN_WORKER_IN_PROCESS=false for the API and start `python -m app.worker`.
"""

import asyncio
import logging
from datetime import date
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings, get_settings
from app.db import engine, session_factory
from app.logging_setup import configure_logging
from app.models import AiTask, AiTaskKind, Language, User
from app.resources import Resources
from app.schemas import BillReading, MessageReply
from app.services.assistant_service import AssistantService
from app.services.bill_service import read_bill
from app.services.gemini_client import AiUnavailableError, MediaInput
from app.services.robot_writer import RobotWriter

logger = logging.getLogger(__name__)

PAUSE_AFTER_FAILURE_SECONDS = 10
BACKGROUND_KINDS = (AiTaskKind.GOAL_EXPLANATION, AiTaskKind.COACH)
STILL_BUSY = "Gemini is too busy to answer. Nothing was lost, so you can try again now or later."
SOMETHING_BROKE = "I could not read this one. Try again, or type it in instead."


class AiWorker:
    def __init__(
        self,
        resources: Resources,
        settings: Settings,
        sessions: async_sessionmaker[AsyncSession],
        poll_seconds: float | None = None,
    ) -> None:
        self._resources = resources
        self._settings = settings
        self._sessions = sessions
        self._poll_seconds = poll_seconds

    async def run(self) -> None:
        """Answer several tasks at once, so one slow recording never holds up the rest."""
        async with asyncio.TaskGroup() as group:
            for _ in range(self._settings.ai_tasks_at_once):
                group.create_task(self._run_one_lane())

    async def _run_one_lane(self) -> None:
        queue = self._resources.ai_queue
        while True:
            try:
                task = await queue.claim_next()
                if task is None:
                    await queue.wait_for_work(self._poll_seconds)
                else:
                    await self._handle(task)
            except (SQLAlchemyError, OSError):
                logger.warning("the worker cannot reach postgresql, trying again soon")
                await asyncio.sleep(PAUSE_AFTER_FAILURE_SECONDS)

    async def _handle(self, task: AiTask) -> None:
        queue = self._resources.ai_queue
        try:
            answer = await self._answer(task)
        except asyncio.CancelledError:
            # The server is stopping. Another one will pick this up where it was.
            await asyncio.shield(queue.put_back(task))
            raise
        except AiUnavailableError:
            await self._give_up(task, STILL_BUSY)
        except (SQLAlchemyError, OSError):
            await queue.put_back(task)
            raise
        except Exception:
            logger.exception("an AI task failed", extra={"kind": task.kind.value})
            await self._give_up(task, SOMETHING_BROKE)
        else:
            if answer is None:
                await queue.discard(task)
            else:
                await queue.finish(task, answer)
            await self._resources.cache.mark_changed(task.user_id)

    async def _give_up(self, task: AiTask, problem: str) -> None:
        if task.kind in BACKGROUND_KINDS:
            # The plain wording is already on screen, so there is nothing to report.
            await self._resources.ai_queue.discard(task)
        else:
            await self._resources.ai_queue.fail(task, problem)

    async def _answer(self, task: AiTask) -> MessageReply | BillReading | None:
        async with self._sessions() as session:
            user = await session.get(User, task.user_id)
        if user is None:
            return None
        request, resources = task.request, self._resources
        match task.kind:
            case AiTaskKind.MESSAGE:
                return await self._assistant(request["today"]).answer_text(
                    user,
                    request["text"],
                    Language(request["language"]),
                    is_ai_allowed=request["is_ai_allowed"],
                )
            case AiTaskKind.VOICE:
                return await self._assistant(request["today"]).answer_voice(
                    user, _attachment(task), Language(request["language"])
                )
            case AiTaskKind.BILL:
                return await read_bill(
                    self._sessions,
                    resources.gemini,
                    resources.storage,
                    user.id,
                    _attachment(task),
                    date.fromisoformat(request["today"]),
                )
            case AiTaskKind.GOAL_EXPLANATION:
                await RobotWriter(self._sessions, resources.gemini).retell_choices(
                    user.id, UUID(request["goal_id"]), date.fromisoformat(request["today"])
                )
            case AiTaskKind.COACH:
                await RobotWriter(self._sessions, resources.gemini).word_ideas(user.id)
        return None

    def _assistant(self, today: str) -> AssistantService:
        return AssistantService(
            self._sessions,
            self._resources.gemini,
            self._resources.documents,
            self._resources.cache,
            date.fromisoformat(today),
            self._settings.gemini_quick_give_up_after_seconds,
        )


def _attachment(task: AiTask) -> MediaInput:
    if task.attachment is None or task.attachment_type is None:
        raise ValueError("The recording or bill is missing")
    return MediaInput(task.attachment, task.attachment_type)


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    resources = Resources.open(settings)
    try:
        await AiWorker(resources, settings, session_factory, settings.worker_poll_seconds).run()
    finally:
        await resources.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
