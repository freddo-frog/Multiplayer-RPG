# 0002: Pure game core, I/O shell around it

**Decision:** `app/game/` = pure functions `(state, action, rng) -> (new_state, events)`. No DB, no Redis, no clock. `app/services/` loads state in a transaction, calls the pure function, writes results + request ID.

**Alternatives:** Logic inside the WS handlers; "active record" models that save themselves.

**Why:** Seeded replay is testable without a DB. All validation lives in one place (server authority). Easy to unit test and explain.

**Trade-off:** More plumbing (loading state into plain dataclasses and back). Worth it.
