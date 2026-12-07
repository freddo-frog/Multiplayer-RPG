"""Smoke tests for the setup itself: app boots, DB + Redis reachable, migrations applied,
scheduler + bus behave."""

import asyncio

from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.bus.event_bus import InMemoryBus
from app.jobs.scheduler import AsyncioScheduler
from app.main import create_app


async def test_health_without_services() -> None:
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


async def test_postgres_migrated(session: AsyncSession) -> None:
    version = (await session.execute(text("SELECT version_num FROM alembic_version"))).scalar()
    assert version is not None


async def test_redis_roundtrip(redis: Redis) -> None:
    await redis.set("k", "v", ex=5)
    assert await redis.get("k") == "v"


async def test_scheduler_replaces_same_key() -> None:
    sched = AsyncioScheduler()
    ran: list[str] = []

    async def job(name: str) -> None:
        ran.append(name)

    sched.run_after(0.05, lambda: job("first"), key="k")
    sched.run_after(0.05, lambda: job("second"), key="k")  # replaces "first"
    await asyncio.sleep(0.15)
    await sched.shutdown()
    assert ran == ["second"]


async def test_bus_isolates_failing_handler() -> None:
    bus = InMemoryBus()
    got: list[dict[str, object]] = []

    async def bad(_: dict[str, object]) -> None:
        raise RuntimeError("boom")

    async def good(e: dict[str, object]) -> None:
        got.append(e)

    bus.subscribe("room:1", bad)
    bus.subscribe("room:1", good)
    await bus.publish("room:1", {"msg": "hi"})
    assert got == [{"msg": "hi"}]
