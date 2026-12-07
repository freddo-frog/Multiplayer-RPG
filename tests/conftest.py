"""Shared fixtures. Tests run against REAL Postgres + Redis (no mocks, no SQLite).

Locally: if a service is down, tests that need it are skipped (run `make up`).
In CI (CI=true): a missing service is a hard failure, so nothing gets skipped silently.

Cleanup is TRUNCATE after each test, not "wrap each test in a rolled-back transaction".
Why: the concurrency tests (two spends of the same gold at once) need two separate
connections that really commit and really block on each other's row locks. A single
rolled-back outer transaction can't show that.
"""

import os
import socket
from collections.abc import AsyncIterator
from urllib.parse import urlparse

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

# Point the app at the TEST database *before* anything reads settings (alembic env.py
# calls get_settings()). Real env vars beat .env in pydantic-settings.
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://rpg:rpg@localhost:5433/rpg_test"
)
TEST_REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["REDIS_URL"] = TEST_REDIS_URL
os.environ["ENV"] = "test"

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from redis.asyncio import Redis  # noqa: E402

from app.config import ROOT, Settings, get_settings  # noqa: E402
from app.db import make_engine, make_sessionmaker  # noqa: E402
from app.redis_client import make_redis  # noqa: E402

get_settings.cache_clear()
IN_CI = os.environ.get("CI", "").lower() == "true"


def _reachable(url: str) -> bool:
    u = urlparse(url)
    try:
        with socket.create_connection((u.hostname or "localhost", u.port or 0), timeout=0.5):
            return True
    except OSError:
        return False


def _require(url: str, name: str) -> None:
    if _reachable(url):
        return
    msg = f"{name} not reachable at {url} (run `make up`)"
    if IN_CI:
        pytest.fail(msg)
    pytest.skip(msg)


@pytest.fixture(scope="session")
def settings() -> Settings:
    return get_settings()


@pytest.fixture(scope="session")
def migrated_db() -> None:
    """Run all migrations once per session. Sync fixture: alembic's env.py calls
    asyncio.run(), which can't run inside the test event loop."""
    _require(TEST_DATABASE_URL, "Postgres")
    cfg = Config(str(ROOT / "alembic.ini"))
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session")
async def engine(settings: Settings, migrated_db: None) -> AsyncIterator[AsyncEngine]:
    eng = make_engine(settings)
    yield eng
    await eng.dispose()


@pytest.fixture
async def sessionmaker(engine: AsyncEngine) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    yield make_sessionmaker(engine)
    # wipe all app tables after each test (keeps alembic_version)
    async with engine.begin() as conn:
        rows = await conn.execute(
            text(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
            )
        )
        tables = [r[0] for r in rows]
        if tables:
            quoted = ", ".join(f'"{t}"' for t in tables)
            await conn.execute(text(f"TRUNCATE {quoted} RESTART IDENTITY CASCADE"))


@pytest.fixture
async def session(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with sessionmaker() as s:
        yield s


@pytest.fixture
async def redis(settings: Settings) -> AsyncIterator[Redis]:
    _require(TEST_REDIS_URL, "Redis")
    r = make_redis(settings)
    await r.flushdb()
    yield r
    await r.flushdb()
    await r.aclose()
