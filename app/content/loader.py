"""Load content/*.yaml, validate it, and fail fast (rule 6).

Two passes:
1. per file: YAML -> Pydantic models (shape, types, ranges)
2. across files: references between them (exits, spawns, loot, requires_item)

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

from app.content.models import Direction, Enemy, Item, Location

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
    if errors:
        # cross-checks on half-loaded data would just add noise
        raise ContentError(errors)

    errors = _check_references(items, enemies, locations)
    if errors:
        raise ContentError(errors)

    return Content(
        items=MappingProxyType(items),
        enemies=MappingProxyType(enemies),
        locations=MappingProxyType(locations),
    )


def _load_file[T: _HasId](
    path: Path, adapter: TypeAdapter[list[T]], errors: list[str]
) -> dict[str, T]:
    name = path.name
    try:
        # a SafeLoader subclass: plain yaml.load can build arbitrary Python objects
        raw = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)  # noqa: S506
    except FileNotFoundError:
        errors.append(f"{name}: file not found in {path.parent}")
        return {}
    except yaml.YAMLError as e:
        errors.append(f"{name}: invalid YAML: {e}")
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
