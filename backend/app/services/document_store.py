"""MongoDB access: recent conversation and learned categories.

None of this is money, so when MongoDB is unreachable reads return nothing, writes are
skipped, and the rest of the app carries on.
"""

import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from pymongo import ASCENDING, DESCENDING, AsyncMongoClient
from pymongo.errors import PyMongoError

from app.models import Category

logger = logging.getLogger(__name__)

FOLLOW_UP_WINDOW = timedelta(minutes=10)
CONVERSATION_DAYS = 1
SECONDS_PER_DAY = 24 * 60 * 60
MAX_LEARNED_PHRASES = 20
PAUSE_AFTER_FAILURE_SECONDS = 30

Document = dict[str, Any]


class DocumentStore:
    def __init__(self, client: AsyncMongoClient[Document], database: str) -> None:
        self._client = client
        self._skip_until = 0.0
        self._turns = client[database]["conversation_turns"]
        self._learned = client[database]["learned_categories"]

    async def _try[Result](
        self, operation: Callable[[], Awaitable[Result]], default: Result
    ) -> Result:
        """Run an operation, or return the default when MongoDB is down.

        After a failure MongoDB is left alone for a while. Otherwise every request during an
        outage would sit through the connection timeout.
        """
        if time.monotonic() < self._skip_until:
            return default
        try:
            return await operation()
        except PyMongoError as error:
            self._skip_until = time.monotonic() + PAUSE_AFTER_FAILURE_SECONDS
            logger.warning("mongodb unavailable", extra={"error_type": type(error).__name__})
            return default

    async def create_indexes(self) -> None:
        """Expiry indexes make MongoDB delete old conversations by itself."""
        await self._try(self._create_indexes, None)

    async def _create_indexes(self) -> None:
        await self._turns.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])
        await self._turns.create_index(
            "created_at", expireAfterSeconds=CONVERSATION_DAYS * SECONDS_PER_DAY
        )
        await self._learned.create_index(
            [("user_id", ASCENDING), ("phrase", ASCENDING)], unique=True
        )

    async def ping(self) -> bool:
        return await self._try(self._ping, False)

    async def _ping(self) -> bool:
        await self._client.admin.command("ping")
        return True

    async def add_turn(self, user_id: UUID, said: str, reply: str, is_question: bool) -> None:
        document = {
            "user_id": str(user_id),
            "said": said,
            "reply": reply,
            "is_question": is_question,
            "created_at": datetime.now(UTC),
        }
        await self._try(lambda: self._turns.insert_one(document), None)

    async def open_question(self, user_id: UUID) -> Document | None:
        """The last turn, if the assistant asked something and is still waiting."""
        turn = await self._try(
            lambda: self._turns.find_one(
                {
                    "user_id": str(user_id),
                    "created_at": {"$gte": datetime.now(UTC) - FOLLOW_UP_WINDOW},
                },
                sort=[("created_at", DESCENDING)],
            ),
            None,
        )
        return turn if turn and turn["is_question"] else None

    async def learn_category(self, user_id: UUID, phrase: str, category: Category) -> None:
        await self._try(
            lambda: self._learned.update_one(
                {"user_id": str(user_id), "phrase": phrase.strip().lower()},
                {"$set": {"category": category.value, "updated_at": datetime.now(UTC)}},
                upsert=True,
            ),
            None,
        )

    async def learned_categories(self, user_id: UUID) -> dict[str, Category]:
        cursor = (
            self._learned.find({"user_id": str(user_id)})
            .sort("updated_at", DESCENDING)
            .limit(MAX_LEARNED_PHRASES)
        )
        documents: list[Document] = await self._try(cursor.to_list, [])
        return {document["phrase"]: Category(document["category"]) for document in documents}

    async def delete_user_data(self, user_id: UUID) -> None:
        """Not optional: deleting an account must fail loudly if data would stay behind."""
        for collection in (self._turns, self._learned):
            await collection.delete_many({"user_id": str(user_id)})

    async def close(self) -> None:
        await self._client.close()
