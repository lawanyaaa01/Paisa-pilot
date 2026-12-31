"""Creates the FastAPI app and includes the routers."""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import engine, session_factory
from app.error_handlers import register_error_handlers
from app.logging_setup import configure_logging
from app.middleware import register_middleware
from app.resources import Resources
from app.routers import (
    assistant,
    auth,
    autopays,
    budgets,
    dashboard,
    events,
    expenses,
    goals,
    health,
    recovery,
    reminders,
    summary,
    users,
)
from app.schemas import ErrorResponse
from app.services.reminder_service import remind_every_hour
from app.worker import AiWorker

settings = get_settings()
configure_logging(settings.log_level)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    resources = Resources.open(settings)
    app.state.resources = resources
    background_tasks = [asyncio.create_task(resources.documents.create_indexes())]
    if settings.run_worker_in_process:
        worker = AiWorker(resources, settings, session_factory)
        background_tasks.append(asyncio.create_task(worker.run()))
    if settings.is_push_configured:
        background_tasks.append(asyncio.create_task(remind_every_hour(session_factory, settings)))

    yield

    for task in background_tasks:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, BaseExceptionGroup):
            await task
    await resources.close()
    await engine.dispose()


app = FastAPI(
    title="GoalGullak API",
    version="2.0.0",
    description="A robot that works out how to reach your savings goals. All money is in paise.",
    lifespan=lifespan,
)

register_error_handlers(app)
register_middleware(app, settings)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Retry-After", "X-Request-ID"],
    max_age=600,
)

api_v1 = APIRouter(
    prefix="/api/v1",
    responses={
        code: {"model": ErrorResponse, "description": description}
        for code, description in {
            401: "Not logged in",
            422: "Invalid input",
            429: "Too many requests",
            503: "A dependency is unavailable",
        }.items()
    },
)
for router in (
    auth.router,
    users.router,
    dashboard.router,
    goals.router,
    assistant.router,
    expenses.router,
    budgets.router,
    autopays.router,
    events.router,
    recovery.router,
    summary.router,
    reminders.router,
):
    api_v1.include_router(router)

app.include_router(api_v1)
app.include_router(health.router)
