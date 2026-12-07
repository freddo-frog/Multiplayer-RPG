# Devlog

Format: built / broke / learned / numbers.

## 2026-12-07: setup
- **Built:** repo, uv project, compose (PG16 + Redis7), Makefile, ruff/mypy/pre-commit, CI with service containers, Alembic (async, baseline migration), test fixtures (real PG/Redis, truncate cleanup), Scheduler + EventBus interfaces, /health + /ready.
- **Broke:** tests hit Postgres.app on 5432 instead of Docker → moved compose to 5433.
- **Learned:**
- **Numbers:**
