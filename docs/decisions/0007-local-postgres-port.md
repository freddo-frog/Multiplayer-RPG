# 0007: Docker Postgres on host port 5433

**Decision:** docker compose maps Postgres to `localhost:5433`. CI uses 5432 (clean runner).

**Why:** Postgres.app already listens on 5432 on my machine. Two different servers on one port means confusing "role does not exist" errors.

**Trade-off:** One non-default port to remember; it's in `.env.example`.
