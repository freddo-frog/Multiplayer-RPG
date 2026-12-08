"""Load content/*.yaml, validate it, and fail fast (rule 6).

Two passes:
1. per file: YAML -> Pydantic models (shape, types, ranges)
2. across files: references between them (exits, spawns, loot, requires_item,
   player.yaml's locations and items)

Every problem is collected and raised together in one ContentError, so one run shows
everything that's wrong instead of one error per restart.

Pure function of a directory: no globals and no caching. The app calls it once at
startup and keeps the result on app.state; tests point it at a tmp dir.
"""

from collections.abc import Hashable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Protocol

import yaml
from pydantic import TypeAdapter, ValidationError

from app.content.models import Armor, Direction, Enemy, Item, Location, PlayerConfig, Weapon

OPPOSITE: dict[Direction, Direction] = {
    "north": "south",
    "south": "north",
    "east": "west",
    "west": "east",
}
_ITEM_TAGS = {"weapon", "armor", "consumable", "material", "key"}


class ContentError(Exception):
    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        lines = "\n".join(f"  - {e}" for e in errors)
        super().__init__(f"{len(errors)} content error(s):\n{lines}")


@dataclass(frozen=True)
class Content:
    """Read-only after load. Lookups by id."""

    items: Mapping[str, Item]
    enemies: Mapping[str, Enemy]
    locations: Mapping[str, Location]
    player: PlayerConfig


class _HasId(Protocol):
    @property
    def id(self) -> str: ...


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate keys. Plain PyYAML keeps the last one silently,
    so two `north:` exits would quietly become one."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        seen: set[Hashable] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in seen:
                raise yaml.constructor.ConstructorError(
                    None, None, f"duplicate key {key!r}", key_node.start_mark
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


_ITEMS = TypeAdapter(list[Item])
_ENEMIES = TypeAdapter(list[Enemy])
_LOCATIONS = TypeAdapter(list[Location])


def load_content(content_dir: Path) -> Content:
    errors: list[str] = []
    items = _load_file(content_dir / "items.yaml", _ITEMS, errors)
    enemies = _load_file(content_dir / "enemies.yaml", _ENEMIES, errors)
    locations = _load_file(content_dir / "locations.yaml", _LOCATIONS, errors)
    player = _load_player(content_dir / "player.yaml", errors)
    if errors or player is None:
        # cross-checks on half-loaded data would just add noise
        raise ContentError(errors)

    errors = _check_references(items, enemies, locations)
    errors += _check_player(player, items, locations)
    if errors:
        raise ContentError(errors)

    return Content(
        items=MappingProxyType(items),
        enemies=MappingProxyType(enemies),
        locations=MappingProxyType(locations),
        player=player,
    )


def _read_yaml(path: Path, errors: list[str]) -> Any:
    """Parse one file. Returns None (and records an error) if it can't be read."""
    try:
        # a SafeLoader subclass: plain yaml.load can build arbitrary Python objects
        return yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)  # noqa: S506
    except FileNotFoundError:
        errors.append(f"{path.name}: file not found in {path.parent}")
    except yaml.YAMLError as e:
        errors.append(f"{path.name}: invalid YAML: {e}")
    return None


def _load_file[T: _HasId](
    path: Path, adapter: TypeAdapter[list[T]], errors: list[str]
) -> dict[str, T]:
    name = path.name
    n_errors = len(errors)
    raw = _read_yaml(path, errors)
    if len(errors) > n_errors:
        return {}

    if not isinstance(raw, list):
        errors.append(f"{name}: top level must be a list of entries")
        return {}

    try:
        models = adapter.validate_python(raw)
    except ValidationError as e:
        for err in e.errors():
            errors.append(f"{name}: {_where(raw, err['loc'])}: {err['msg']}")
        return {}

    by_id: dict[str, T] = {}
    for m in models:
        if m.id in by_id:
            errors.append(f"{name}: duplicate id {m.id!r}")
        by_id[m.id] = m
    return by_id


def _where(raw: list[Any], loc: tuple[int | str, ...]) -> str:
    """Turn a Pydantic error location like (0, 'weapon', 'damage_bonus') into
    'rusty_sword.damage_bonus'."""
    if not loc:
        return "?"
    idx, *rest = loc
    label = f"#{idx}"
    if isinstance(idx, int) and idx < len(raw) and isinstance(raw[idx], dict):
        label = str(raw[idx].get("id", label))
    # drop the union tag Pydantic inserts for Item ('weapon', 'armor', ...)
    if rest and rest[0] in _ITEM_TAGS:
        rest = rest[1:]
    return ".".join([label, *map(str, rest)])


def _check_references(
    items: Mapping[str, Item],
    enemies: Mapping[str, Enemy],
    locations: Mapping[str, Location],
) -> list[str]:
    errors: list[str] = []

    for enemy in enemies.values():
        for entry in enemy.loot:
            if entry.item not in items:
                errors.append(f"enemy {enemy.id}: loot item {entry.item!r} doesn't exist")

    for loc in locations.values():
        for direction, target_id in loc.exits.items():
            target = locations.get(target_id)
            if target is None:
                errors.append(f"location {loc.id}: exit {direction} -> unknown {target_id!r}")
                continue
            back = OPPOSITE[direction]
            if target.exits.get(back) != loc.id:
                errors.append(
                    f"location {loc.id}: exit {direction} -> {target_id}, "
                    f"but {target_id} has no {back} exit back"
                )

        if loc.safe and loc.spawns is not None:
            errors.append(f"location {loc.id}: safe locations can't have spawns")

        if loc.spawns is not None:
            for spawn in loc.spawns.enemies:
                if spawn.id not in enemies:
                    errors.append(f"location {loc.id}: spawn enemy {spawn.id!r} doesn't exist")

        if loc.requires_item is not None and loc.requires_item not in items:
            errors.append(f"location {loc.id}: requires_item {loc.requires_item!r} doesn't exist")

    return errors


def _load_player(path: Path, errors: list[str]) -> PlayerConfig | None:
    n_errors = len(errors)
    raw = _read_yaml(path, errors)
    if len(errors) > n_errors:
        return None
    if not isinstance(raw, dict):
        errors.append(f"{path.name}: top level must be a mapping")
        return None
    try:
        return PlayerConfig.model_validate(raw)
    except ValidationError as e:
        for err in e.errors():
            where = ".".join(map(str, err["loc"])) or "?"
            errors.append(f"{path.name}: {where}: {err['msg']}")
        return None


def _check_player(
    player: PlayerConfig,
    items: Mapping[str, Item],
    locations: Mapping[str, Location],
) -> list[str]:
    errors: list[str] = []

    for field in ("start_location", "respawn_location"):
        loc_id = getattr(player, field)
        loc = locations.get(loc_id)
        if loc is None:
            errors.append(f"player: {field} {loc_id!r} doesn't exist")
        elif not loc.safe:
            # spawning (or respawning after death) straight into a fight is a death loop
            errors.append(f"player: {field} {loc_id!r} must be a safe location")

    for item_id, qty in player.starting_items.items():
        item = items.get(item_id)
        if item is None:
            errors.append(f"player: starting item {item_id!r} doesn't exist")
            continue
        cap = item.max_stack if item.max_stack is not None else 1
        if qty > cap:
            errors.append(f"player: starting item {item_id!r} qty {qty} is over its cap of {cap}")

    slots: tuple[tuple[str, type[Weapon] | type[Armor]], ...] = (
        ("weapon", Weapon),
        ("armor", Armor),
    )
    for slot, kind in slots:
        item_id = getattr(player.starting_equipment, slot)
        if item_id is None:
            continue
        item = items.get(item_id)
        if item is None:
            errors.append(f"player: starting {slot} {item_id!r} doesn't exist")
        elif not isinstance(item, kind):
            errors.append(f"player: starting {slot} {item_id!r} is a {item.type}, not a {slot}")
        elif item_id not in player.starting_items:
            # equipped items live in the inventory too, so you can't equip what you don't hold
            errors.append(f"player: starting {slot} {item_id!r} isn't in starting_items")

    return errors
