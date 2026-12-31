"""PostgreSQL engine, session factory and the get_db dependency."""

import ssl
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

from sqlalchemy import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import Settings, get_settings

# Parameters that hosted providers put in the URL but asyncpg does not accept.
LIBPQ_ONLY_PARAMETERS = ("sslmode", "channel_binding")
LOCAL_SSL_MODES = {"disable", "allow", "prefer"}


def parse_database_url(raw_url: str) -> tuple[URL, dict[str, Any]]:
    """Turn a provider's connection string into an asyncpg URL plus connect arguments."""
    url = make_url(raw_url)
    ssl_mode = url.query.get("sslmode", "disable")
    url = url.set(drivername="postgresql+asyncpg").difference_update_query(LIBPQ_ONLY_PARAMETERS)

    connect_args: dict[str, Any] = {
        "timeout": 10,
        "command_timeout": 15,
        # Safe behind a transaction-mode pooler, which cannot keep prepared statements.
        "statement_cache_size": 0,
        "prepared_statement_name_func": lambda: f"__goalgullak_{uuid4()}__",
    }
    if ssl_mode not in LOCAL_SSL_MODES:
        connect_args["ssl"] = ssl.create_default_context()
    return url, connect_args


def create_engine(settings: Settings) -> AsyncEngine:
    url, connect_args = parse_database_url(settings.database_url.get_secret_value())
    return create_async_engine(
        url,
        connect_args=connect_args,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_timeout=10,
        # Serverless Postgres drops idle connections, so test one before using it.
        pool_pre_ping=True,
        pool_recycle=300,
    )


engine = create_engine(get_settings())
session_factory = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        yield session
