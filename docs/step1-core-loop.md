# Step 1 proposal: core loop (look/move, PvE combat, loot, inventory)

## Context
Pre-coding is basically done: content YAML (5 locations / 3 enemies / 5 items) + loader + 20-ish validation tests exist (`app/content/loader.py`, `app/content/models.py`, `tests/test_content.py`). `docs/plan.md` still shows checklist item 8 unchecked, so tick it. `app/game/state.py` is empty, there are no DB tables yet (baseline migration is empty), and `app/services/` + `app/ws/` are empty.

Goal for step 1 (from plan.md): **invalid move rejected · same seed + actions → same outcome · duplicate request_id → applied once · loot adds item once.** Budget: ~5 days.

**Who writes what** (per CLAUDE.md): I generate the boilerplate (player.yaml loader, SQLAlchemy models + migration from columns you approve, WS plumbing, the HTML page). **You write** `app/game/*` (rules) and `app/services/*` (txn/lock/idempotency). For each one I explain the approach and review your code. I can write test stubs if you ask.

---

## Scope (what "core loop" means here)
Actions: `look`, `inventory` (reads) · `move <dir>` · `attack` · `use <item>` · `flee` · `rest` (safe locations only, full HP) · `equip <item>` (stretch).
Death → respawn at `town_square` with full HP, no gold penalty (keeps gold paths minimal for now). XP is stored but there are **no levels** (that's scope creep).

**Not in step 1:** accounts/tokens (step 2), chat, energy, levels, shops, selling.

---

## Sub-steps (in order, each ends green)

### 1a. Player baseline in YAML (me, ~1h): DONE
Starting stats are content too (rule 6), so add `content/player.yaml`: `start_location`, `max_hp`, `base_damage: [1,3]`, `base_defense`, `starting_items`, `starting_equipment`, `respawn_location`, `flee_chance`. Add a `PlayerConfig` model + cross-checks (location and items exist) to the loader, with tests in `tests/test_content.py`.

### 1b. Pure state + movement (you, ~0.5 day)
`app/game/state.py`: frozen dataclasses with no ORM types: `CharacterState` (location_id, hp, max_hp, gold, xp, inventory: `Mapping[item_id, qty]`, weapon_id, armor_id, in_combat) and `CombatState` (enemy_id, enemy_hp, turn, status).
`app/game/movement.py`: `move(state, direction, content) -> Result | Rejected`. The checks: exit exists, not in combat, `requires_item` is held.
- **Approach tip:** return a typed result (`Ok(new_state, events)` / `Rejected(reason_code)`) and don't raise. Rejections are normal game flow, not errors, and stable reason codes make them easy to test.
- Tests: `tests/game/test_movement.py`: unknown dir, locked hollow_oak without/with key, moving while in combat.

### 1c. Seeded combat + loot (you, ~1.5 days, the meaty one)
`app/game/rng.py`, `app/game/combat.py`, `app/game/loot.py`.
- **RNG derivation:** `random.Random(f"{seed}:{turn}")` gives each turn its own RNG. String seeding is deterministic across runs. **Don't** use `hash()`, because str hashing is randomized per process (PYTHONHASHSEED), so replays would break between restarts. Per-turn RNGs also mean adding a roll to one turn doesn't shift every later turn.
- **Encounter = start of combat:** when you move into an unsafe location, the service generates `seed = secrets.randbits(63)`. The encounter roll and the enemy pick come from `rng(seed, turn=0)`, so the whole fight (including whether it happened) replays from the seed. No encounter → nothing stored.
- **Turn:** player acts (attack / use / flee), then the enemy hits back if it's alive. Damage is `roll(base) + weapon_bonus - defense`, minimum 1. Flee rolls `flee_chance`, and on a fail the enemy gets a free hit.
- **Win:** gold roll + an independent roll per loot line. Unique items are skipped if already held. Stacks are capped at `max_stack` and the overflow is skipped with a "bag full" event. → **Decision for you:** do non-stackable non-unique items (leather_vest) cap at 1, or allow qty > 1? I'd cap at 1 for now.
- **Replay:** `replay(start_snapshot, seed, actions, content) -> final state` is just a fold over the actions. That's the "same seed + same actions → same result" test, and it needs no DB.
- ⚠️ The replay needs the character's stats **at combat start** (hp, equipped gear), so the combats row stores a `start_snapshot` JSONB. Changing content YAML later also changes replays: note it in the decision note, but don't build content versioning now.
- Tests: `tests/game/test_combat.py`: replay determinism (property-style: 200 random seeds × random action lists, replay twice and compare), min-1 damage, death, unique key not duplicated, stack cap.

### 1d. Schema + migration (me scaffold, you approve columns, ~0.5 day)
Proposed (from plan.md, adjusted):
- `players` (id, created_at, is_guest): the minimal version now, so characters have an FK. Step 2 adds sessions/email.
- `characters` (id, player_id FK, location_id, hp, max_hp, gold BIGINT `CHECK gold>=0`, xp, weapon_id null, armor_id null, created_at)
- `inventory` (character_id, item_id, qty `CHECK qty>0`, PK(character_id, item_id))
- `combats` (id, character_id, enemy_id, seed BIGINT, start_snapshot JSONB, status, created_at) + **partial unique index**: one `active` combat per character.
- `combat_actions` (combat_id, seq, action JSONB, PK(combat_id, seq))
- `processed_requests` (request_id UUID PK, character_id, action_type, response JSONB, created_at)
Dropping the `version` column until the load test asks for it (YAGNI; 0004 already says pessimistic first).

### 1e. Service shell (you, ~1 day)
`app/services/actions.py`: one function shape for every mutating action:
1. `BEGIN`
2. `INSERT processed_requests ... ON CONFLICT DO NOTHING RETURNING` → no row back = replay → return the stored response
3. `SELECT character FOR UPDATE` (this serializes *all* of one character's actions, including two tabs; the combat rows are only touched under this lock)
4. load state → call the pure fn → write the diff (character, inventory upserts/deletes, combat + combat_action rows)
5. store the response in processed_requests → `COMMIT`

⚠️ Things I'll be checking in review:
- **Same request_id with a different action** (bug or malicious client): store `action_type` (or a payload hash) and reject on mismatch instead of returning a wrong cached response.
- **Seed leaks:** the seed never goes into a response, event, log line or exception message. Only reveal it after the combat ends, if ever.
- **Never `await` the socket inside the txn.** Do the txn, commit, then send.
- Reads (`look`, `inventory`) skip idempotency and locking, and must not roll encounters.
- `processed_requests` grows forever: fine for now, add a TTL cleanup job later (note it in the devlog).

Tests (`tests/services/`, real PG): duplicate request_id → loot granted once · two concurrent `attack`s on one character → serialized, turn seq has no gaps/dupes · invalid move → rejected and nothing written · death → respawn · concurrent spend test is deferred to step 5 (no gold spending exists yet), but the CHECK constraint test goes in now.

### 1f. Thin WS + page so it's actually playable (me plumbing / you dispatch, ~1 day)
- `app/ws/`: connection manager, envelope parse (Pydantic, rejects unknown `type`), **one message at a time per connection** (plan.md risk #2), result/event send. `dispatch(type) -> service fn` is yours.
- **Dev-only auth stub:** first message `{"type":"auth","dev_character_id":...}` accepted **only when `ENV=dev`** and hard-rejected otherwise, with a test proving it's off in prod/test. Step 2 replaces it with real tokens. ⚠️ Without that guard, anyone could play as anyone.
- `static/index.html` + `app.js`: text log, input, exit/attack buttons, dark theme, `textContent` only. The client generates a UUID per intent and reuses it on retry.
- `sync` → snapshot (location, hp, inventory, active combat sans seed).

### 1g. Wrap-up
- Decision notes: `0008-combat-rng.md` (per-turn derivation, why not `hash()`, start_snapshot), `0009-dev-auth-stub.md`.
- plan.md: tick checklist #8 and mark step 1 done. Update the CLAUDE.md status line.
- Devlog entry.

---

## Critical files
New: `content/player.yaml`, `app/game/{state,rng,movement,combat,loot}.py`, `app/models/{player,character,inventory,combat,request}.py`, `alembic/versions/0002_core_loop.py`, `app/services/actions.py`, `app/ws/{manager,protocol,dispatch}.py`, `static/`, `tests/game/`, `tests/services/`.
Touch: `app/content/{models,loader}.py`, `app/models/__init__.py` (register models for autogenerate), `app/main.py` (WS route, static mount), `docs/plan.md`.
Reuse: `load_content` / `Content` (pass content in as an arg, never import it globally), `make_sessionmaker`, conftest `sessionmaker` fixture (TRUNCATE cleanup already suits the concurrency tests).

## Verification
- `make up && make migrate && make test && make lint`: all green locally and in CI (CI=true makes PG/Redis tests fail instead of skipping).
- The 4 plan.md "done when" tests exist by name and pass.
- Manual: `ENV=dev make run` → open the page → walk to the forest → fight a wolf → loot → die once → respawn → get the key → enter hollow_oak. Double-click attack and check the DB shows one combat_action.

## Scope watch
If 1c runs over 2 days, cut `equip` and `flee` (start with the sword equipped, fights to the death) and push on. Don't touch accounts until step 2.
