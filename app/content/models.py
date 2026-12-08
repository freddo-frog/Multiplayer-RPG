"""Pydantic schemas for the YAML in content/.

Shape checks only: types, ranges, unknown keys. Checks *between* files (exits point at
real locations, loot points at real items) live in loader.py, because a single model
can't see the other files.

All models are frozen (content is read-only after startup) and forbid extra keys, so a
typo like `damge:` fails at startup instead of being silently ignored.
"""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

# ---------- shared field types ----------

# lowercase snake_case ids: stable keys for the DB and the wire protocol
Id = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]

# strict=True: reject 1.5 and "3" instead of coercing. Gold is an integer (rule 4).
NonNegInt = Annotated[int, Field(strict=True, ge=0)]
PosInt = Annotated[int, Field(strict=True, gt=0)]

# probability for one roll of the fight's seeded RNG
Chance = Annotated[float, Field(ge=0.0, le=1.0)]

Direction = Literal["north", "south", "east", "west"]


def _min_le_max(r: tuple[int, int]) -> tuple[int, int]:
    if r[0] > r[1]:
        raise ValueError(f"range min {r[0]} is greater than max {r[1]}")
    return r


# [min, max], inclusive
IntRange = Annotated[tuple[NonNegInt, NonNegInt], AfterValidator(_min_le_max)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------- items ----------


class _ItemBase(_Model):
    id: Id
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    value: NonNegInt
    stackable: bool
    max_stack: PosInt | None = None
    unique: bool = False  # max 1 per player
    tradeable: bool = True

    @model_validator(mode="after")
    def _stacking_is_consistent(self) -> "_ItemBase":
        if self.stackable and self.max_stack is None:
            raise ValueError("stackable items need max_stack")
        if not self.stackable and self.max_stack is not None:
            raise ValueError("max_stack set on a non-stackable item")
        if self.unique and self.stackable:
            raise ValueError("unique items can't be stackable")
        return self


class Weapon(_ItemBase):
    type: Literal["weapon"]
    slot: Literal["weapon"]
    damage_bonus: NonNegInt


class Armor(_ItemBase):
    type: Literal["armor"]
    slot: Literal["body"]  # add head/legs/... here when they exist
    defense_bonus: NonNegInt


class Effect(_Model):
    heal: PosInt


class Consumable(_ItemBase):
    type: Literal["consumable"]
    effect: Effect
    usable_in_combat: bool = False


class Material(_ItemBase):
    type: Literal["material"]


class Key(_ItemBase):
    type: Literal["key"]


# `type` picks the model, so a weapon can't carry `effect` and errors name the right fields
Item = Annotated[Weapon | Armor | Consumable | Material | Key, Field(discriminator="type")]


# ---------- enemies ----------


class LootEntry(_Model):
    item: Id
    chance: Chance  # each entry rolls independently


class Enemy(_Model):
    id: Id
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    hp: PosInt
    damage: IntRange
    defense: NonNegInt
    xp: NonNegInt
    gold: IntRange
    loot: tuple[LootEntry, ...] = ()


# ---------- locations ----------


class SpawnEntry(_Model):
    id: Id  # enemy id
    weight: PosInt


class Spawns(_Model):
    chance: Chance
    enemies: tuple[SpawnEntry, ...] = Field(min_length=1)


class Location(_Model):
    id: Id
    name: str = Field(min_length=1)
    region: Id
    safe: bool
    description: str = Field(min_length=1)
    exits: dict[Direction, Id] = Field(min_length=1)
    spawns: Spawns | None = None
    requires_item: Id | None = None  # the server checks this on move, never the client


# ---------- player baseline (player.yaml) ----------


class StartingEquipment(_Model):
    weapon: Id | None = None
    armor: Id | None = None


class PlayerConfig(_Model):
    start_location: Id
    respawn_location: Id
    max_hp: PosInt
    base_damage: IntRange
    base_defense: NonNegInt
    flee_chance: Chance
    starting_gold: NonNegInt  # strict int: gold is never a float (rule 4)
    starting_items: dict[Id, PosInt] = Field(default_factory=dict)
    starting_equipment: StartingEquipment = StartingEquipment()
