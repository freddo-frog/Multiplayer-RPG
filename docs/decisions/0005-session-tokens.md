# 0005: Opaque session tokens

**Decision:** Random 32-byte token sent to the client; only its sha256 hash is stored in `sessions`. The WS authenticates with the first message, not a query param.

**Alternatives:** JWT.

**Why:** Revocable instantly (delete the row). A leaked DB doesn't leak usable tokens. Keeping it out of the URL keeps it out of access logs.

**Trade-off:** A DB (or cache) lookup per connect. Only once per connection, so cheap.
