# CLAUDE.md

Multiplayer, browser-based text dungeon crawler, playable from one link (no install, guest play). It's my portfolio project for a junior backend role: I'm self-taught and need to explain every part of it in interviews. Target: solid public version in about a month.

**Goals:** 10-30 returning players, load test with 1,000 simulated concurrent players, and a write-up of what broke and how I fixed it.

## How to work with me

I'm building this to learn. This matters more than speed.

- **Core systems (combat, economy, sync, PvP): don't write the implementation.** Explain the approach and why, show a small example from a different problem if it helps, then let me write it and review it. Writing tests or stubs with signatures is fine if I ask.
- Treat anything that touches gold, items, turns, idempotency or cross-instance messaging as core.
- **Boilerplate and setup** (config, Docker, CI, tooling, schemas): full code is fine.
- Explain the *why*: alternatives and trade-offs, briefly.
- Flag race conditions, security holes and scaling problems whenever you see them, even if I didn't ask.
- Casual and concise. I write in shorthand, so match it.
- If I'm overthinking or scope-creeping, say so and point me back to the build order.

## Stack

- Python 3.12+, FastAPI, WebSockets
- PostgreSQL (permanent data), Alembic migrations
- Redis (live state, pub/sub, presence, leaderboards)
- Frontend: lightweight, text-first, mobile-friendly, dark theme
- Docker, GitHub Actions, cheap cloud host
- Tooling: `uv`, `ruff`, `mypy`, `pytest` + `pytest-asyncio`, `pre-commit`, `pydantic-settings`

## Layout

```
app/{api,ws,game,models,content}   # app/content = loaders + validation
app/services/                      # txn + locking + idempotency shell around app/game (pure)
app/jobs/                          # Scheduler protocol + asyncio stand-in
app/bus/                           # EventBus protocol: in-memory now, Redis pub/sub at step 7
content/                           # YAML game data
tests/
docs/plan.md                       # architecture + build order (keep status current)
docs/decisions/                    # one short note per decision
docs/devlog.md
```

## Commands

```
make up        # Postgres (host port 5433!) + Redis via docker compose
make test      # pytest (skips PG/Redis tests locally if down; CI=true makes them fail)
make lint      # ruff + mypy
make fmt       # ruff fix + format
make migrate   # alembic upgrade head
make revision m="msg"   # autogenerate migration
make run       # uvicorn with reload
```

## Rules that must not break

1. **Server is authoritative.** The client sends requests and renders results. Validate every action server-side (adjacency, ownership, turn, state).
2. **Idempotency.** Every action carries a request ID or turn number. Retries and double-clicks apply once.
3. **Items and gold** change only inside a DB transaction with locking. For these, record the request ID in the *same* transaction. Lock multiple rows in a consistent order (avoids deadlocks in trades).
4. **Gold is an integer.** Never float.
5. **Seeded randomness.** Combat must replay from seed + action log. Seeds come from the server; a client must never be able to choose or predict one.
6. **Content lives in YAML**, not code. Validate with Pydantic at startup and fail fast.
7. **Multi-instance safe.** No shared game state in process memory. Redis pub/sub relays chat and events; it can drop messages, so never use it as the record of truth.
8. **Losing Redis must never lose items, gold or progress.**
9. **No secrets in git.** Use `.env` and keep `.env.example` current.

**PvP:** turn-based: challenge → accept → turns → finish, with turn timeouts and a 60s reconnect window.

**Background jobs** (turn timers, energy refills, daily quests, world events) will run on my separate distributed job queue. Don't block on it: use a simple stand-in (asyncio / APScheduler) behind an interface so it can be swapped.

## Testing

Real Postgres and Redis (locally and as CI service containers). Must cover:

- same seed + same actions → same result
- same request ID twice → applied once
- two concurrent spends of the same gold → one succeeds, never negative
- invalid actions are rejected

## Build order

Do these in order. Don't start the next until the current one works and is tested.

1. Core loop: locations, movement, single-player combat, inventory
2. Accounts (guest first, upgrade later), saving progress
3. Chat in one room → who's online → multiple rooms/channels
4. Turn-based PvP
5. Trading
6. Leaderboards
7. Second server instance with Redis pub/sub
8. Load test (1,000 bots), metrics, error alerts, deploys, backups
9. Real players, feedback, write-up

**Not now:** classes, crafting, guilds, fancy UI, k8s.

## Habits

- Decision notes go in `docs/decisions/`: decision / alternatives / why / trade-off.
- At the end of a session, remind me to add a few lines to `docs/devlog.md` (built, broke, learned, any numbers).

## Current status

Setup done (repo, tooling, CI, Alembic baseline, test fixtures, decision notes 0001-0007). Remaining pre-coding: starter content YAML + loader (~5 locations, 3 enemies, 5 items). Then step 1.

_(Update this as you go.)_
