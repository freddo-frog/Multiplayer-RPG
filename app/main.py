"""App entrypoint: `uvicorn app.main:app`."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.health import router as health_router
from app.config import Settings, get_settings
from app.content.loader import load_content
from app.db import make_engine, make_sessionmaker
from app.redis_client import make_redis


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Fail fast (rule 6): bad content stops startup before any connections open.
        app.state.content = load_content(settings.content_dir)
        engine = make_engine(settings)
        redis = make_redis(settings)
        app.state.settings = settings
        app.state.engine = engine
        app.state.sessionmaker = make_sessionmaker(engine)
        app.state.redis = redis
        try:
            yield
        finally:
            await redis.aclose()
            await engine.dispose()

    app = FastAPI(title="RPG", lifespan=lifespan)
    app.include_router(health_router)
    return app


app = create_app()
