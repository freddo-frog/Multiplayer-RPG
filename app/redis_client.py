"""Redis client. Redis is a cache/relay only: everything in it must be rebuildable from
Postgres, and losing it must never lose items, gold or progress (CLAUDE.md rule 8)."""

from redis.asyncio import Redis

from app.config import Settings


def make_redis(settings: Settings) -> Redis:
    return Redis.from_url(str(settings.redis_url), decode_responses=True)
