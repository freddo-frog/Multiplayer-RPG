# 0004: Pessimistic row locks for gold/items

**Decision:** `SELECT ... FOR UPDATE` on the rows being changed, in one transaction, always locking in ascending id order. Request ID is inserted into `processed_requests` in the same transaction. DB CHECK constraints (`gold >= 0`, `qty > 0`) as a backstop.

**Alternatives:** Optimistic locking (`version` column + retry); Redis locks; a single-writer queue per player.

**Why:** Simplest to reason about and prove correct. Contention is low (a player mostly touches their own rows). Ordered locking prevents trade deadlocks.

**Trade-off:** Hot rows serialize. If the load test shows lock waits, revisit (optimistic for low-conflict paths).
