"""Async SQLite (WAL) database engine, session management, and safe schema upgrades."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from .config import get_settings
from .models import Base


def _configure_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA busy_timeout=10000;")
    finally:
        cursor.close()


class DatabaseManager:
    """Holds the AsyncEngine and session factory for an app or test instance."""

    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = database_url or get_settings().resolved_database_url()
        self.engine: AsyncEngine = create_async_engine(
            self.database_url,
            echo=False,
            future=True,
            connect_args={"timeout": 30},
        )
        event.listen(self.engine.sync_engine, "connect", _configure_sqlite_pragmas)
        self.session_factory = async_sessionmaker(
            self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    async def init_schema(self) -> None:
        """Create tables and apply additive column migrations on existing v1 databases."""
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await self._upgrade_existing_columns(conn)

    async def _upgrade_existing_columns(self, conn: Any) -> None:
        additive_columns: dict[str, list[tuple[str, str]]] = {
            "rankings": [
                ("top_competitors_json", "TEXT"),
            ],
            "google_api_keys": [
                ("provider", "TEXT DEFAULT 'serper' NOT NULL"),
            ],
            "schedules": [
                ("schedule_mode", "TEXT DEFAULT 'interval' NOT NULL"),
                ("run_time", "TEXT DEFAULT '03:00' NOT NULL"),
                ("timezone", "TEXT DEFAULT 'Europe/Istanbul' NOT NULL"),
                ("weekdays_json", "TEXT DEFAULT '[0,1,2,3,4,5,6]' NOT NULL"),
                ("window_enabled", "BOOLEAN DEFAULT 0 NOT NULL"),
                ("window_start", "TEXT DEFAULT '02:00' NOT NULL"),
                ("window_end", "TEXT DEFAULT '06:00' NOT NULL"),
                ("started_at", "TEXT"),
                ("claim_token", "TEXT"),
                ("claimed_at", "TEXT"),
                ("last_outcome", "TEXT"),
                ("last_error", "TEXT"),
                ("remaining_keywords_json", "TEXT"),
                ("resume_context_json", "TEXT"),
            ],
        }
        for table_name, cols in additive_columns.items():
            res = await conn.execute(text(f"PRAGMA table_info({table_name})"))
            existing = {row[1] for row in res.fetchall()}
            for col_name, col_def in cols:
                if col_name not in existing:
                    await conn.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}")
                    )

    async def dispose(self) -> None:
        await self.engine.dispose()

    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self.session_factory() as db:
            yield db
