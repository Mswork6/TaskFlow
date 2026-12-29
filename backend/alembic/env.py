import asyncio
from logging import basicConfig, INFO
from os import getenv

from alembic import context
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.models import Base

basicConfig(level=INFO, format="%(levelname)s [%(name)s] %(message)s")


def run_migrations(connection: Connection, version_table_schema: str | None) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        compare_server_default=True,
        version_table_schema=version_table_schema,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    settings = Settings()
    version_table_schema = "taskflow_migration" if settings.app_environment == "production" else None
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations, version_table_schema)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    context.configure(
        dialect_name="postgresql",
        target_metadata=Base.metadata,
        literal_binds=True,
        version_table_schema="taskflow_migration" if getenv("APP_ENVIRONMENT") == "production" else None,
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(run_migrations_online())
