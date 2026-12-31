"""Long-lived clients, opened once when the process starts and shared by every request."""

from dataclasses import dataclass

from pymongo import AsyncMongoClient
from redis.asyncio import ConnectionPool, Redis

from app.cache import Cache, RateLimiter, RedisGate
from app.config import Settings
from app.db import session_factory
from app.services.ai_queue import AiQueue
from app.services.document_store import Document, DocumentStore
from app.services.gemini_client import GeminiClient
from app.services.object_storage import ObjectStorage

REDIS_TIMEOUT_SECONDS = 2
MONGODB_TIMEOUT_MILLISECONDS = 3000


@dataclass(frozen=True, slots=True)
class Resources:
    redis: RedisGate
    cache: Cache
    rate_limiter: RateLimiter
    documents: DocumentStore
    gemini: GeminiClient
    storage: ObjectStorage
    ai_queue: AiQueue

    @classmethod
    def open(cls, settings: Settings) -> "Resources":
        redis = RedisGate(_open_redis(settings))
        mongo: AsyncMongoClient[Document] = AsyncMongoClient(
            settings.mongodb_url.get_secret_value(),
            serverSelectionTimeoutMS=MONGODB_TIMEOUT_MILLISECONDS,
            connectTimeoutMS=MONGODB_TIMEOUT_MILLISECONDS,
            tz_aware=True,
        )
        return cls(
            redis=redis,
            cache=Cache(redis),
            rate_limiter=RateLimiter(redis),
            documents=DocumentStore(mongo, settings.mongodb_database),
            gemini=GeminiClient(settings),
            storage=ObjectStorage(settings),
            ai_queue=AiQueue(session_factory, settings),
        )

    async def close(self) -> None:
        await self.redis.close()
        await self.documents.close()


def _open_redis(settings: Settings) -> Redis | None:
    if settings.redis_url is None:
        return None
    return Redis(
        connection_pool=ConnectionPool.from_url(
            settings.redis_url.get_secret_value(),
            socket_connect_timeout=REDIS_TIMEOUT_SECONDS,
            socket_timeout=REDIS_TIMEOUT_SECONDS,
        )
    )
