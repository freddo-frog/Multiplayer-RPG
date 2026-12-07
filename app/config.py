"""App settings. Everything configurable comes from env vars / .env, never from code."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, PostgresDsn, RedisDsn
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    env: str = "dev"  # dev | test | prod
    database_url: PostgresDsn = Field(
        default=PostgresDsn("postgresql+asyncpg://rpg:rpg@localhost:5433/rpg"),
    )
    redis_url: RedisDsn = Field(default=RedisDsn("redis://localhost:6379/0"))

    # Pool size is per instance. 1,000 sockets must NOT mean 1,000 DB connections.
    db_pool_size: int = 10
    db_max_overflow: int = 5

    content_dir: Path = ROOT / "content"
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
