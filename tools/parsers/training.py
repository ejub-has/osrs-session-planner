"""Parser for 'Pay-to-play <Skill> training' pages.

These pages have no uniform schema (inspected 2026-12-03): each method is a section such as
"Levels 20-47/58: Fly fishing" with one or more tables whose columns vary (XP/h, GP/h, AFK or 3-tick
variants). Requirements are written as prose under the heading. The parser extracts what it can and
keeps the raw prose as `notes` so nothing is silently lost.
"""
from __future__ import annotations

import re
from typing import Any

from bs4 import Tag

from .common import (
    clean_text, element_texts, extract_skill_levels, parse_number, slugify, soup_of,
    split_sections, table_rows, text_of,
)

LEVELS_RE = re.compile(r"^Levels?\s+(\d+)\s*(?:[–—-]\s*(\d+))?(?:\s*/\s*(\d+))?\s*\+?\s*[:\-–—]?\s*(.*)$", re.I)
QUEST_RE = re.compile(
    r"(?:completion of|completing|complete|completed|after finishing|requires? the quest)\s+([A-Z][A-Za-z0-9'!?:\- ]{2,60}?)(?=,| and | to |\.|;|$)"
)
NOT_QUESTS = {"the", "a", "an", "it", "this", "that", "level", "levels"}


def _xp_columns(header: list[str]) -> list[tuple[int, str]]:
    cols: list[tuple[int, str]] = []
    for i, h in enumerate(header):
        low = h.lower()
        if "xp" in low or "exp" in low:
            variant = re.sub(r"(xp|exp)\s*(/|per)?\s*(h|hr|hour)?", "", h, flags=re.I)
            variant = clean_text(variant.strip(" ()-:/"))
            cols.append((i, variant))
    return cols


def _gp_column(header: list[str]) -> int | None:
    for i, h in enumerate(header):
        low = h.lower()
        if ("gp" in low or "profit" in low or "cost" in low) and "xp" not in low and "/xp" not in low:
            return i
    return None


def _level_column(header: list[str]) -> int | None:
    for i, h in enumerate(header):
        if "level" in h.lower() and "xp" not in h.lower():
            return i
    return None


def _quests_from_prose(prose: str) -> list[str]:
    found: list[str] = []
    for m in QUEST_RE.finditer(prose):
        name = clean_text(m.group(1)).strip(" .,;")
        if name.lower() not in NOT_QUESTS and name not in found:
            found.append(name)
    return found


def parse_training_page(html: str, skill: str, page_url: str) -> tuple[list[dict[str, Any]], list[str]]:
    soup = soup_of(html)
    sections = split_sections(soup)
    warnings: list[str] = []
    methods: list[dict[str, Any]] = []

    for idx, sec in enumerate(sections):
        m = LEVELS_RE.match(sec["title"])
        own_tables = [t for el in sec["elements"] for t in ([el] if el.name == "table" else el.find_all("table"))]
        # Child sections (deeper headings) contribute their tables to this method.
        child_tables: list[Tag] = []
        for later in sections[idx + 1:]:
            if later["level"] <= sec["level"]:
                break
            child_tables.extend(t for el in later["elements"] for t in ([el] if el.name == "table" else el.find_all("table")))
        tables = own_tables + child_tables
        if not tables or not sec["title"]:
            continue
        prose = " ".join(element_texts(sec["elements"]))
        lo = hi = None
        name = sec["title"]
        if m:
            lo = int(m.group(1))
            hi = max(int(g) for g in (m.group(2), m.group(3)) if g) if (m.group(2) or m.group(3)) else None
            name = clean_text(m.group(4)) or sec["title"]
        for table in tables:
            header, body = table_rows(table)
            xp_cols = _xp_columns(header)
            if not xp_cols or not body:
                continue
            i_level, i_gp = _level_column(header), _gp_column(header)
            for i_xp, variant in xp_cols:
                by_level: list[list[int]] = []
                gp_value = None
                best_xp = -1
                for cells in body:
                    if i_xp >= len(cells):
                        continue
                    xp = parse_number(text_of(cells[i_xp]))
                    if xp is None or xp <= 0:
                        continue
                    level = parse_number(text_of(cells[i_level])) if i_level is not None and i_level < len(cells) else None
                    if level is not None and 1 <= level <= 126:
                        by_level.append([int(level), int(xp)])
                    if xp > best_xp:
                        best_xp = xp
                        if i_gp is not None and i_gp < len(cells):
                            gp_value = parse_number(text_of(cells[i_gp]))
                if best_xp <= 0:
                    continue
                by_level = sorted({lv: x for lv, x in by_level}.items())
                by_level = [list(p) for p in by_level]
                min_level = lo if lo is not None else (by_level[0][0] if by_level else 1)
                label = name if not variant or len(xp_cols) == 1 else f"{name} ({variant})"
                skills = [{"skill": skill, "level": min_level}] if min_level > 1 else []
                for sk, lv in extract_skill_levels(prose).items():
                    if sk != skill and not any(s["skill"] == sk for s in skills):
                        skills.append({"skill": sk, "level": lv})
                methods.append({
                    "id": slugify(skill, label, min_level),
                    "type": "xp",
                    "skill": skill,
                    "name": label,
                    "min_level": min_level,
                    "max_level": hi,
                    "xp_hr": int(best_xp),
                    "xp_hr_by_level": by_level or None,
                    "gp_hr": int(gp_value) if gp_value is not None else None,
                    "members": True,
                    "requirements": {"skills": skills, "quests": _quests_from_prose(prose), "diaries": [], "items": [], "other": []},
                    "notes": prose[:300] if prose else None,
                    "url": page_url + (f"#{sec['id']}" if sec.get("id") else ""),
                })
    if not methods:
        warnings.append(f"{skill}: no methods with an XP/hr column were found on {page_url}.")
    seen: dict[str, int] = {}
    for meth in methods:
        seen[meth["id"]] = seen.get(meth["id"], 0) + 1
        if seen[meth["id"]] > 1:
            meth["id"] = f"{meth['id']}-{seen[meth['id']]}"
    for meth in methods:
        if meth["xp_hr_by_level"] is None:
            del meth["xp_hr_by_level"]
        if not meth["notes"]:
            del meth["notes"]
    return methods, warnings
