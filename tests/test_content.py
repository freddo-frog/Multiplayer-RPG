import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.config import ROOT
from app.content.loader import ContentError, load_content
from app.content.models import Consumable, Key, Weapon

REAL_CONTENT = ROOT / "content"


@pytest.fixture
def content_dir(tmp_path: Path) -> Path:
    for f in REAL_CONTENT.glob("*.yaml"):
        shutil.copy(f, tmp_path / f.name)
    return tmp_path


def edit(content_dir: Path, file: str, change: Callable[[list[dict[str, Any]]], None]) -> None:
    """Load a YAML file as plain data, change it, write it back."""
    path = content_dir / file
    data = yaml.safe_load(path.read_text())
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False))


def by_id(data: list[dict[str, Any]], id_: str) -> dict[str, Any]:
    return next(d for d in data if d["id"] == id_)


def errors_for(content_dir: Path) -> list[str]:
    with pytest.raises(ContentError) as exc:
        load_content(content_dir)
    return exc.value.errors


def assert_error(content_dir: Path, *fragments: str) -> None:
    errors = errors_for(content_dir)
    assert any(all(f in e for f in fragments) for e in errors), errors


# ---------- happy path ----------


def test_real_content_loads() -> None:
    c = load_content(REAL_CONTENT)
    assert len(c.items) == 5
    assert len(c.enemies) == 3
    assert len(c.locations) == 5
    assert isinstance(c.items["rusty_sword"], Weapon)
    assert isinstance(c.items["healing_herb"], Consumable)
    assert isinstance(c.items["mossy_key"], Key)
    assert c.enemies["bandit"].gold == (4, 10)
    assert c.locations["hollow_oak"].requires_item == "mossy_key"
    assert c.player.start_location == "town_square"
    assert c.player.starting_equipment.weapon == "rusty_sword"


def test_content_is_read_only() -> None:
    c = load_content(REAL_CONTENT)
    with pytest.raises(TypeError):
        c.items["new"] = c.items["rusty_sword"]  # type: ignore[index]
    with pytest.raises(ValueError, match="frozen"):
        c.enemies["wolf"].hp = 999  # type: ignore[misc]


# ---------- file-level problems ----------


def test_missing_file(content_dir: Path) -> None:
    (content_dir / "items.yaml").unlink()
    assert_error(content_dir, "items.yaml", "not found")


def test_invalid_yaml(content_dir: Path) -> None:
    (content_dir / "enemies.yaml").write_text("- id: wolf\n  hp: [unclosed\n")
    assert_error(content_dir, "enemies.yaml", "invalid YAML")


def test_duplicate_yaml_key(content_dir: Path) -> None:
    # PyYAML would silently keep the second `north`
    (content_dir / "locations.yaml").write_text(
        (content_dir / "locations.yaml")
        .read_text()
        .replace("    north: town_gate\n", "    north: town_gate\n    north: forest_path\n", 1)
    )
    assert_error(content_dir, "locations.yaml", "duplicate key 'north'")


def test_top_level_must_be_list(content_dir: Path) -> None:
    (content_dir / "items.yaml").write_text("rusty_sword: {}\n")
    assert_error(content_dir, "items.yaml", "must be a list")


def test_duplicate_id(content_dir: Path) -> None:
    edit(content_dir, "enemies.yaml", lambda d: d.append(dict(by_id(d, "wolf"))))
    assert_error(content_dir, "enemies.yaml", "duplicate id 'wolf'")


# ---------- shape (models.py) ----------


def test_unknown_key_rejected(content_dir: Path) -> None:
    edit(content_dir, "enemies.yaml", lambda d: by_id(d, "wolf").update(damge=[1, 3]))
    assert_error(content_dir, "wolf.damge", "Extra inputs")


def test_gold_must_be_int(content_dir: Path) -> None:
    edit(content_dir, "enemies.yaml", lambda d: by_id(d, "bandit").update(gold=[1.5, 10]))
    assert_error(content_dir, "bandit.gold")


def test_range_min_above_max(content_dir: Path) -> None:
    edit(content_dir, "enemies.yaml", lambda d: by_id(d, "wolf").update(damage=[5, 1]))
    assert_error(content_dir, "wolf.damage", "greater than max")


def test_chance_above_one(content_dir: Path) -> None:
    edit(content_dir, "enemies.yaml", lambda d: by_id(d, "wolf")["loot"][0].update(chance=1.5))
    assert_error(content_dir, "wolf.loot.0.chance")


def test_bad_id_format(content_dir: Path) -> None:
    edit(content_dir, "items.yaml", lambda d: by_id(d, "wolf_pelt").update(id="Wolf Pelt"))
    assert_error(content_dir, "items.yaml", "id")


def test_unknown_item_type(content_dir: Path) -> None:
    edit(content_dir, "items.yaml", lambda d: by_id(d, "wolf_pelt").update(type="potion"))
    assert_error(content_dir, "wolf_pelt", "tag")


def test_field_from_other_item_type_rejected(content_dir: Path) -> None:
    # a weapon can't carry a consumable's effect
    edit(content_dir, "items.yaml", lambda d: by_id(d, "rusty_sword").update(effect={"heal": 5}))
    assert_error(content_dir, "rusty_sword.effect", "Extra inputs")


def test_stackable_needs_max_stack(content_dir: Path) -> None:
    edit(content_dir, "items.yaml", lambda d: by_id(d, "wolf_pelt").pop("max_stack"))
    assert_error(content_dir, "wolf_pelt", "need max_stack")


def test_unique_cant_stack(content_dir: Path) -> None:
    edit(
        content_dir,
        "items.yaml",
        lambda d: by_id(d, "mossy_key").update(stackable=True, max_stack=5),
    )
    assert_error(content_dir, "mossy_key", "unique items can't be stackable")


# ---------- references (loader.py) ----------


def test_exit_to_unknown_location(content_dir: Path) -> None:
    edit(
        content_dir,
        "locations.yaml",
        lambda d: by_id(d, "town_square")["exits"].update(west="nowhere"),
    )
    assert_error(content_dir, "town_square", "unknown 'nowhere'")


def test_one_way_exit(content_dir: Path) -> None:
    edit(content_dir, "locations.yaml", lambda d: by_id(d, "town_gate")["exits"].pop("south"))
    assert_error(content_dir, "town_square", "no south exit back")


def test_safe_location_with_spawns(content_dir: Path) -> None:
    edit(
        content_dir,
        "locations.yaml",
        lambda d: by_id(d, "town_square").update(
            spawns={"chance": 0.1, "enemies": [{"id": "wolf", "weight": 1}]}
        ),
    )
    assert_error(content_dir, "town_square", "safe locations can't have spawns")


def test_spawn_unknown_enemy(content_dir: Path) -> None:
    edit(
        content_dir,
        "locations.yaml",
        lambda d: by_id(d, "forest_path")["spawns"]["enemies"][0].update(id="dragon"),
    )
    assert_error(content_dir, "forest_path", "'dragon'")


def test_loot_unknown_item(content_dir: Path) -> None:
    edit(content_dir, "enemies.yaml", lambda d: by_id(d, "wolf")["loot"][0].update(item="fang"))
    assert_error(content_dir, "wolf", "'fang'")


def test_requires_unknown_item(content_dir: Path) -> None:
    edit(
        content_dir,
        "locations.yaml",
        lambda d: by_id(d, "hollow_oak").update(requires_item="gold_key"),
    )
    assert_error(content_dir, "hollow_oak", "'gold_key'")


def test_all_errors_reported_together(content_dir: Path) -> None:
    def break_two(d: list[dict[str, Any]]) -> None:
        by_id(d, "wolf")["loot"][0]["item"] = "fang"
        by_id(d, "bandit")["loot"][0]["item"] = "dagger"

    edit(content_dir, "enemies.yaml", break_two)
    errors = errors_for(content_dir)
    assert len(errors) == 2, errors


# ---------- player.yaml ----------


def edit_player(content_dir: Path, change: Callable[[dict[str, Any]], None]) -> None:
    path = content_dir / "player.yaml"
    data = yaml.safe_load(path.read_text())
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False))


def test_player_file_missing(content_dir: Path) -> None:
    (content_dir / "player.yaml").unlink()
    assert_error(content_dir, "player.yaml", "not found")


def test_player_must_be_mapping(content_dir: Path) -> None:
    (content_dir / "player.yaml").write_text("- start_location: town_square\n")
    assert_error(content_dir, "player.yaml", "must be a mapping")


def test_player_unknown_key(content_dir: Path) -> None:
    edit_player(content_dir, lambda d: d.update(max_hpp=20))
    assert_error(content_dir, "player.yaml", "max_hpp", "Extra inputs")


def test_player_gold_must_be_int(content_dir: Path) -> None:
    edit_player(content_dir, lambda d: d.update(starting_gold=1.5))
    assert_error(content_dir, "player.yaml", "starting_gold")


def test_player_unknown_start_location(content_dir: Path) -> None:
    edit_player(content_dir, lambda d: d.update(start_location="moon"))
    assert_error(content_dir, "start_location", "'moon'")


def test_player_respawn_must_be_safe(content_dir: Path) -> None:
    edit_player(content_dir, lambda d: d.update(respawn_location="forest_path"))
    assert_error(content_dir, "respawn_location", "must be a safe location")


def test_player_unknown_starting_item(content_dir: Path) -> None:
    edit_player(content_dir, lambda d: d["starting_items"].update(dagger=1))
    assert_error(content_dir, "starting item 'dagger'")


def test_player_starting_qty_over_cap(content_dir: Path) -> None:
    # rusty_sword isn't stackable, so the cap is 1
    edit_player(content_dir, lambda d: d["starting_items"].update(rusty_sword=2))
    assert_error(content_dir, "rusty_sword", "over its cap")


def test_player_equipment_wrong_slot(content_dir: Path) -> None:
    def herb_as_weapon(d: dict[str, Any]) -> None:
        d["starting_equipment"]["weapon"] = "healing_herb"

    edit_player(content_dir, herb_as_weapon)
    assert_error(content_dir, "starting weapon 'healing_herb'", "not a weapon")


def test_player_equipment_not_held(content_dir: Path) -> None:
    edit_player(content_dir, lambda d: d["starting_items"].pop("rusty_sword"))
    assert_error(content_dir, "starting weapon 'rusty_sword'", "isn't in starting_items")
