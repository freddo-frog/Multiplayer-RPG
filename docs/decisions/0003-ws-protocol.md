# 0003: WebSocket message protocol

**Decision:** Client sends `{type, request_id, payload}`. Server replies `{type:"result", request_id, ok, data|error}` and pushes `{type:"event", seq, ...}`. Client sends `sync` on a gap or reconnect and gets a full snapshot.

**Alternatives:** REST for actions + WS only for pushes; Socket.IO acks.

**Why:** `request_id` gives idempotency (retries apply once). `seq` + `sync` means a dropped pub/sub message is detected and repaired from Postgres.

**Trade-off:** The client has to track seq and generate UUIDs. Small.
