"""Our own database: async SQLAlchemy Core over Postgres (production) or SQLite (development, tests).

Tables are declared by each feature (e.g. src/inventory_app/models.py) on `metadata` and created
at startup with `create_tables()`. There is no migration tool yet: a column added later needs an
ALTER TABLE by hand (or Alembic, once the schema starts changing).
"""
import logging
from typing import Optional
from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from src.config.env_config import RESOURCES_DIR, settings

logger = logging.getLogger(__name__)

metadata = MetaData()

DEV_SQLITE_PATH = RESOURCES_DIR / "logistics.sqlite3"


def async_url(url: str) -> str:
    """postgresql://… → postgresql+asyncpg://…; empty → the local SQLite file."""
    url = (url or "").strip()
    if not url:
        return f"sqlite+aiosqlite:///{DEV_SQLITE_PATH.as_posix()}"
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix):]
    return url


def build_engine(url: str) -> AsyncEngine:
    url = async_url(url)
    if url.startswith("postgresql+asyncpg"):
        # statement_cache_size=0: works behind PgBouncer / Supabase's transaction pooler too.
        return create_async_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5,
                                   connect_args={"statement_cache_size": 0})
    return create_async_engine(url)


_engine: Optional[AsyncEngine] = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        if not settings.DATABASE_URL:
            logger.warning("DATABASE_URL is not set: using the local SQLite file %s (development only)", DEV_SQLITE_PATH)
        _engine = build_engine(settings.DATABASE_URL)
    return _engine


def use_engine(engine: AsyncEngine) -> None:
    """Point the app at another engine (tests use an in-memory SQLite database)."""
    global _engine
    _engine = engine


async def create_tables() -> None:
    # Import the table modules so they register on `metadata` before create_all.
    import src.inventory_app.models  # noqa: F401
    import src.boutique_app.models  # noqa: F401
    import src.wallet_app.models  # noqa: F401
    import src.inventory_app.booking_models  # noqa: F401
    async with get_engine().begin() as conn:
        await conn.run_sync(metadata.create_all)


async def close_engine() -> None:
    global _engine
    if _engine is not None:
        await _engine.dispose()
        _engine = None
