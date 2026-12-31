"""Redis cache and rate limits. Redis is optional: without it the app still works.

Without Redis nothing is cached, and rate limits are counted inside this one process.
"""

import hashlib
import json
import logging
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.errors import RateLimitedError

logger = logging.getLogger(__name__)

SCREEN_TTL_SECONDS = 60
VERSION_TTL_SECONDS = 24 * 60 * 60
PAUSE_AFTER_FAILURE_SECONDS = 60


def hash_key(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


class RedisGate:
    """Runs a Redis operation, or returns the default when Redis is missing or down.

    After a failure Redis is left alone for a while. Otherwise every request during an outage
    would sit through the connection timeout.
    """

    def __init__(self, redis: Redis | None) -> None:
        self._redis = redis
        self._skip_until = 0.0

    async def run[Result](
        self, operation: Callable[[Redis], Awaitable[Result]], default: Result
    ) -> Result:
        if self._redis is None or time.monotonic() < self._skip_until:
            return default
        try:
            return await operation(self._redis)
        except RedisError as error:
            self._skip_until = time.monotonic() + PAUSE_AFTER_FAILURE_SECONDS
            logger.warning(
                "redis unavailable, continuing without it",
                extra={"error_type": type(error).__name__},
            )
            return default

    async def ping(self) -> bool:
        return bool(await self.run(lambda redis: redis.ping(), False))

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()


class Cache:
    def __init__(self, gate: RedisGate) -> None:
        self._gate = gate

    async def get_json(self, key: str) -> Any | None:
        value = await self._gate.run(lambda redis: redis.get(key), None)
        return json.loads(value) if value is not None else None

    async def set_json(self, key: str, value: Any, ttl_seconds: int) -> None:
        await self._gate.run(lambda redis: redis.set(key, json.dumps(value), ex=ttl_seconds), None)

    async def screen_key(self, screen: str, user_id: UUID, today: str) -> str | None:
        """A key holding the user's data version.

        Every write raises the version. A slow request that read old data therefore stores it
        under an old key that nobody reads again, instead of overwriting fresh numbers.
        """
        version = await self._gate.run(
            lambda redis: _get_or(redis, f"version:{user_id}", b"0"), None
        )
        return None if version is None else f"{screen}:{user_id}:{today}:{version.decode()}"

    async def mark_changed(self, user_id: UUID) -> None:
        version = str(time.time_ns())
        await self._gate.run(
            lambda redis: redis.set(f"version:{user_id}", version, ex=VERSION_TTL_SECONDS), None
        )


async def _get_or(redis: Redis, key: str, default: bytes) -> bytes | None:
    return await redis.get(key) or default


class RateLimiter:
    """Fixed-window counter shared by every API instance, or by this one without Redis."""

    def __init__(self, gate: RedisGate) -> None:
        self._gate = gate
        self._local_counts: Counter[tuple[str, int]] = Counter()
        self._local_expiry: dict[tuple[str, int], int] = {}

    async def check(self, name: str, identity: str, limit: int, window_seconds: int) -> None:
        now = int(time.time())
        window = now // window_seconds
        key = f"rate:{name}:{hash_key(identity)}"
        window_end = (window + 1) * window_seconds

        async def count_in_redis(redis: Redis) -> int | None:
            async with redis.pipeline(transaction=True) as pipeline:
                pipeline.incr(f"{key}:{window}")
                pipeline.expire(f"{key}:{window}", window_seconds)
                count, _ = await pipeline.execute()
                return int(count)

        count = await self._gate.run(count_in_redis, None)
        if count is None:
            count = self._count_locally((key, window), window_end, now)
        if count > limit:
            raise RateLimitedError(
                "Too many requests. Wait a moment and try again.", window_end - now
            )

    def _count_locally(self, key: tuple[str, int], window_end: int, now: int) -> int:
        for old in [item for item, expires_at in self._local_expiry.items() if expires_at <= now]:
            del self._local_expiry[old], self._local_counts[old]
        self._local_expiry[key] = window_end
        self._local_counts[key] += 1
        return self._local_counts[key]
