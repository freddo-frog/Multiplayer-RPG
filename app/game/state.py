# ===== SET UP: =====
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


class CombatStatus(StrEnum):
    ACTIVE = "active"
    WON = "won"
    LOST = "lost"
    FLED = "fled"


@dataclass(frozen=True, slots=True)
class CombatState:
    enemy_id: str
    enemy_hp: int
    turn: int = 0
    status: CombatStatus = CombatStatus.ACTIVE


# playerclass
@dataclass(frozen=True, slots=True)
class CharacterState:
    location_id: str
    hp: int
    max_hp: int
    gold: int
    xp: int
    inventory: Mapping[str, int]
    weapon_id: str | None
    armor_id: str | None
