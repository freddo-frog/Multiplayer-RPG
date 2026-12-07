# 0006: Redis is cache + relay only

**Decision:** Redis holds presence, pub/sub, leaderboards, rate limits. Everything is rebuildable from Postgres. Jobs and pub/sub messages are nudges, never the record.

**Alternatives:** Keep live combat/PvP state in Redis for speed.

**Why:** Rule 8: losing Redis must never lose items, gold or progress. A test flushes Redis and checks a rebuild.

**Trade-off:** More Postgres writes per action. Measure in the load test before optimizing.
