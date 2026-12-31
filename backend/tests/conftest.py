"""API tests use real PostgreSQL, MongoDB and Redis from docker-compose. Gemini is faked."""

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from datetime import date
from typing import Any
from uuid import uuid4

os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = os.getenv(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/goalgullak_test"
)
os.environ["MONGODB_URL"] = os.getenv("TEST_MONGODB_URL", "mongodb://localhost:27017")
os.environ["MONGODB_DATABASE"] = "goalgullak_test"
os.environ["REDIS_URL"] = os.getenv("TEST_REDIS_URL", "redis://localhost:6379/15")
os.environ["JWT_SECRET"] = "a-test-only-secret-that-is-long-enough"
os.environ["LOG_LEVEL"] = "WARNING"

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings

# Ignore the developer's own .env, so tests behave the same everywhere.
Settings.model_config["env_file"] = None

from app.clock import current_date
from app.db import engine
from app.main import app
from app.models import Base
from app.services.gemini_client import AiUnavailableError, GeminiClient

JOINED_ON = date(2026, 10, 1)
TODAY = date(2026, 12, 18)
RUPEE = 100


class FakeGemini(GeminiClient):
    """Returns queued answers, and fails like the real service when none are left."""

    def __init__(self) -> None:
        self.answers: list[Any] = []
        self.requests: list[str] = []

    @property
    def is_configured(self) -> bool:
        return True

    async def generate(self, instructions, text, answer_type, media=None, **_):  # type: ignore[no-untyped-def]
        self.requests.append(text)
        if not self.answers:
            raise AiUnavailableError("no answer queued")
        return answer_type.model_validate(self.answers.pop(0))

    async def speak(self, text: str) -> bytes:
        return b"RIFF-fake-audio"


@pytest.fixture(scope="session", autouse=True)
async def running_app() -> AsyncIterator[None]:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    async with app.router.lifespan_context(app):
        await app.state.resources.redis.run(lambda redis: redis.flushdb(), None)
        yield


@pytest.fixture(autouse=True)
def fixed_today() -> Iterator[None]:
    app.dependency_overrides[current_date] = lambda: TODAY
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def gemini(monkeypatch: pytest.MonkeyPatch) -> FakeGemini:
    fake = FakeGemini()
    object.__setattr__(app.state.resources, "gemini", fake)
    return fake


@pytest.fixture
async def anonymous(running_app: None) -> AsyncIterator[AsyncClient]:
    # Each test gets its own address, so rate limits in one never affect another.
    transport = ASGITransport(app=app, client=(str(uuid4()), 1234), raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test/api/v1") as client:
        yield client


async def answer_of(client: AsyncClient, response: Any) -> dict[str, Any]:
    """Wait for the background worker to finish a task, as the app does by polling."""
    assert response.status_code == 202, response.text
    task: dict[str, Any] = response.json()
    for _ in range(200):
        if task["status"] in ("done", "failed"):
            return task
        await asyncio.sleep(0.02)
        task = (await client.get(f"/ai-tasks/{task['id']}")).json()
    raise AssertionError(f"still {task['status']}")


async def sign_up(client: AsyncClient) -> str:
    response = await client.post(
        "/auth/register",
        json={
            "email": f"{uuid4().hex}@example.com",
            "password": "correct-horse-battery",
            "display_name": "Asha",
        },
    )
    assert response.status_code == 201, response.text
    return str(response.json()["access_token"])


@pytest.fixture
async def client(anonymous: AsyncClient, gemini: FakeGemini) -> AsyncClient:
    """A signed-up person earning ₹20,000 from the 1st, tracking since October."""
    app.dependency_overrides[current_date] = lambda: JOINED_ON
    anonymous.headers["Authorization"] = f"Bearer {await sign_up(anonymous)}"
    response = await anonymous.patch(
        "/users/me", json={"monthly_income_paise": 20_000 * RUPEE, "payday": 1}
    )
    assert response.status_code == 200, response.text
    app.dependency_overrides[current_date] = lambda: TODAY
    return anonymous
