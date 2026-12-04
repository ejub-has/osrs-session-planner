"""Curated gear ladders (best first) per combat style and slot.

This is the one hand-maintained dataset in the project. The wiki has no single machine-readable
"best in slot" list, so the ordering here is a general ranking, not a per-boss calculation. Skill
requirements are checked against each item's wiki lead by the gear audit in tools/build_catalog.py. The audit
only reports disagreements (data/gear-audit.json); a person changes values here after reading the wiki text.
The 2026-12-04 audit found 18 requirements that differed from the wiki, and all 18 were updated from the lead text.

Quests, diaries and minigames are notes only: they never decide whether an item counts as usable.
"""
from __future__ import annotations

from typing import Any


def item(name: str, reqs: dict[str, int] | None = None, notes: list[str] | None = None,
         two_handed: bool = False) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "name": name,
        "reqs": [{"skill": s, "level": lv} for s, lv in (reqs or {}).items()],
    }
    if notes:
        entry["notes"] = notes
    if two_handed:
        entry["two_handed"] = True
    return entry


LADDERS: dict[str, dict[str, Any]] = {
    "melee": {
        "label": "Melee",
        "slots": {
            "weapon": [
                item("Scythe of vitur", {"Attack": 80, "Strength": 90}, two_handed=True),
                item("Osmumten's fang", {"Attack": 82}),
                item("Ghrazi rapier", {"Attack": 80}),
                item("Abyssal tentacle", {"Attack": 75}),
                item("Abyssal whip", {"Attack": 70}),
                item("Dragon scimitar", {"Attack": 60}, ["Quest: Monkey Madness I"]),
            ],
            "shield": [
                item("Avernic defender", {"Attack": 70, "Defence": 70}),
                item("Dragon defender", {"Defence": 60}),
                item("Rune defender", {"Attack": 40, "Defence": 40}),
            ],
            "head": [
                item("Torva full helm", {"Defence": 80}),
                item("Neitiznot faceguard", {"Defence": 70}),
                item("Helm of neitiznot", {"Defence": 55}, ["Quest: The Fremennik Isles"]),
                item("Berserker helm", {"Defence": 45}),
            ],
            "cape": [
                item("Infernal cape"),
                item("Fire cape"),
            ],
            "neck": [
                item("Amulet of rancour", {"Hitpoints": 90}),
                item("Amulet of torture", {"Hitpoints": 75}),
                item("Amulet of fury"),
            ],
            "body": [
                item("Torva platebody", {"Defence": 80}),
                item("Bandos chestplate", {"Defence": 65}),
                item("Fighter torso", {"Defence": 40}, ["Minigame: Barbarian Assault"]),
            ],
            "legs": [
                item("Torva platelegs", {"Defence": 80}),
                item("Bandos tassets", {"Defence": 65}),
                item("Rune platelegs", {"Defence": 40}),
            ],
            "hands": [
                item("Ferocious gloves", {"Attack": 80, "Defence": 80}),
                item("Barrows gloves", {"Defence": 41}, ["Quest: Recipe for Disaster"]),
            ],
            "feet": [
                item("Primordial boots", {"Strength": 75, "Defence": 75}),
                item("Bandos boots", {"Defence": 65}),
                item("Dragon boots", {"Defence": 60}),
                item("Rune boots", {"Defence": 40}),
            ],
            "ring": [
                item("Berserker ring (i)"),
                item("Ring of suffering (i)"),
                item("Warrior ring"),
            ],
        },
    },
    "ranged": {
        "label": "Ranged",
        "slots": {
            "weapon": [
                item("Twisted bow", {"Ranged": 85}, two_handed=True),
                item("Bow of faerdhinen", {"Ranged": 80, "Agility": 70}, ["Quest: Song of the Elves"], two_handed=True),
                item("Toxic blowpipe", {"Ranged": 75}),
                item("Zaryte crossbow", {"Ranged": 80}),
                item("Armadyl crossbow", {"Ranged": 70}),
                item("Dragon hunter crossbow", {"Ranged": 70}),
                item("Rune crossbow", {"Ranged": 61}),
            ],
            "shield": [
                item("Twisted buckler", {"Ranged": 75, "Defence": 75}),
            ],
            "head": [
                item("Masori mask (f)", {"Ranged": 80, "Defence": 80}),
                item("Armadyl helmet", {"Ranged": 70, "Defence": 70}),
                item("Karil's coif", {"Ranged": 70, "Defence": 70}),
                item("Robin hood hat", {"Ranged": 40}),
            ],
            "cape": [
                item("Ava's assembler", {"Ranged": 70}, ["Quest: Dragon Slayer II"]),
                item("Ava's accumulator", {"Ranged": 50}, ["Quest: Animal Magnetism"]),
                item("Ava's attractor", {"Ranged": 30}),
            ],
            "neck": [
                item("Necklace of anguish", {"Hitpoints": 75}),
                item("Amulet of fury"),
            ],
            "body": [
                item("Masori body (f)", {"Ranged": 80, "Defence": 80}),
                item("Armadyl chestplate", {"Ranged": 70, "Defence": 70}),
                item("Karil's leathertop", {"Ranged": 70, "Defence": 70}),
            ],
            "legs": [
                item("Masori chaps (f)", {"Ranged": 80, "Defence": 80}),
                item("Armadyl chainskirt", {"Ranged": 70, "Defence": 70}),
                item("Karil's leatherskirt", {"Ranged": 70, "Defence": 70}),
            ],
            "hands": [
                item("Zaryte vambraces", {"Ranged": 80, "Defence": 45}),
                item("Barrows gloves", {"Defence": 41}, ["Quest: Recipe for Disaster"]),
            ],
            "feet": [
                item("Pegasian boots", {"Ranged": 75, "Defence": 75}),
                item("Dragon boots", {"Defence": 60}),
                item("Snakeskin boots", {"Ranged": 30, "Defence": 30}),
            ],
            "ring": [
                item("Archers ring (i)"),
                item("Ring of suffering (i)"),
            ],
        },
    },
    "magic": {
        "label": "Magic",
        "slots": {
            "weapon": [
                item("Tumeken's shadow", {"Magic": 85}),
                item("Sanguinesti staff", {"Magic": 82}),
                item("Kodai wand", {"Magic": 80}),
                item("Trident of the swamp", {"Magic": 78}),
                item("Staff of the dead", {"Magic": 75, "Attack": 75}),
            ],
            "shield": [
                item("Arcane spirit shield", {"Defence": 75, "Magic": 65, "Prayer": 70}),
                item("Mage's book", {"Magic": 60}, ["Quest: Mage Arena"]),
            ],
            "head": [
                item("Ancestral hat", {"Magic": 75, "Defence": 65}),
                item("Virtus mask", {"Magic": 78, "Defence": 75}),
                item("Ahrim's hood", {"Magic": 70, "Defence": 70}),
                item("Infinity hat", {"Magic": 50, "Defence": 25}),
            ],
            "cape": [
                item("Imbued saradomin cape", {"Magic": 60}, ["Quest: Mage Arena II"]),
            ],
            "neck": [
                item("Occult necklace", {"Magic": 70}),
                item("Amulet of fury"),
            ],
            "body": [
                item("Ancestral robe top", {"Magic": 75, "Defence": 65}),
                item("Virtus robe top", {"Magic": 78, "Defence": 75}),
                item("Ahrim's robetop", {"Magic": 70, "Defence": 70}),
                item("Infinity top", {"Magic": 50, "Defence": 25}),
            ],
            "legs": [
                item("Ancestral robe bottom", {"Magic": 75, "Defence": 65}),
                item("Virtus robe bottom", {"Magic": 78, "Defence": 75}),
                item("Ahrim's robeskirt", {"Magic": 70, "Defence": 70}),
                item("Infinity bottoms", {"Magic": 50, "Defence": 25}),
            ],
            "hands": [
                item("Tormented bracelet", {"Hitpoints": 75}),
                item("Barrows gloves", {"Defence": 41}, ["Quest: Recipe for Disaster"]),
            ],
            "feet": [
                item("Eternal boots", {"Magic": 75, "Defence": 75}),
                item("Infinity boots", {"Magic": 50, "Defence": 25}),
            ],
            "ring": [
                item("Seers ring (i)"),
                item("Ring of suffering (i)"),
            ],
        },
    },
}


def build_gear_document(reviewed: str) -> dict[str, Any]:
    """Shape consumed by the site (data/gear.json)."""
    styles: dict[str, Any] = {}
    for key, style in LADDERS.items():
        styles[key] = {
            "label": style["label"],
            "slots": {
                slot: [dict(i, reqs_source="curated") for i in items]
                for slot, items in style["slots"].items()
            },
        }
    return {
        "meta": {
            "curated": True,
            "reviewed": reviewed,
            "note": (
                "Ladders are a general best-first ranking, not a per-boss calculation. Skill "
                "requirements are checked against the wiki by the Refresh data workflow."
            ),
        },
        "styles": styles,
    }
