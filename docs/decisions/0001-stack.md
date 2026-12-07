# 0001: Stack

**Decision:** Python 3.12 + FastAPI + WebSockets, Postgres (truth), Redis (cache/relay), uv/ruff/mypy/pytest, Docker for local services.

**Alternatives:** Node/TS + Socket.IO; Go; Django Channels.

**Why:** FastAPI has native async + websockets and pydantic validation built in. Python is what I know best, so the interesting part (concurrency, consistency) gets the attention, not the language.

**Trade-off:** Python is slower per core than Go/Node. Fine at this scale; the load test will show where the real limits are (likely DB connections, not CPU).
