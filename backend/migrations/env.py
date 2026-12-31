"""Runs migrations with the app's own settings, so no database URL sits in alembic.ini."""

import asyncio

from alembic import context
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.config import get_settings
from app.db import parse_database_url
from app.models import Base

# Any fixed number works. Every instance must use the same one.
MIGRATION_LOCK_ID = 7_214_991


def migrate(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        # When several instances start together, one migrates and the others wait.
        connection.execute(text(f"SELECT pg_advisory_xact_lock({MIGRATION_LOCK_ID})"))
        context.run_migrations()


async def run_online() -> None:
    settings = get_settings()
    secret_url = settings.migration_database_url or settings.database_url
    url, connect_args = parse_database_url(secret_url.get_secret_value())
    engine = create_async_engine(url, connect_args=connect_args, poolclass=NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(migrate)
        await connection.commit()
    await engine.dispose()


asyncio.run(run_online())
