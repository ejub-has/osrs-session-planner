"""Parser for 'Pay-to-play <Skill> training' pages.

Verified against the real Pay-to-play Fishing training page (captured 2026-12-04). Each method is a section
headed like "Levels 20-47/58: Fly fishing". Its tables use multi-row headers with colspan and rowspan, and
skill icons (<span data-skill>) mark which skill a sub-column belongs to, for example a 'Level' group with a
Hunter and a Fishing column, or an 'XP/h' group with Fishing, Hunter and Total columns. The parser expands the
header grid, picks the column that belongs to the page's skill, and keeps one method per XP/h group
(AFK versus 3-tick, for instance). Requirements are written as prose, so only sentences that say a skill is
required (and are not in parentheses or marked optional) are turned into requirements; the paragraphs are kept
as notes so nothing is lost.
"""
from __future__ import annotations

import re
import urllib.parse
from typing import Any

from bs4 import Tag

from .common import (
    clean_text, expand_table, extract_skill_levels, first_int, parse_number, slugify, soup_of,
    split_sections, text_of,
)

LEVELS_RE = re.compile(r"^Levels?\s+((?:\d+\s*[/\u2013\u2014-]?\s*)+)\+?\s*:?\s*(.*)$", re.I)
XP_RE = re.compile(r"\bxp\s*/\s*(?:h|hr|hour)\b|\bxp\s+per\s+hour\b|\bexp\w*\s*/\s*(?:h|hr)\b|\bexperience\s+per\s+hour\b", re.I)
GP_RE = re.compile(r"\b(?:gp|profit)\s*/\s*(?:h|hr|hour)\b|\bgp\s+per\s+hour\b", re.I)
LEVEL_RE = re.compile(r"\blevels?\b|\blvl\b", re.I)
SKIP_RE = re.compile(r"\bavg\b|\bincl\b|\bper\s+(?:fish|kill|shoal|log|task)\b|\bgp\s*/\s*xp\b|\bxp\s*/\s*gp\b", re.I)
QUEST_RE = re.compile(
    r"(?:completion of|completing|complete|completed|after finishing|requires? the quest)\s+([A-Z][A-Za-z0-9'!?:\- ]{2,60}?)(?=,| and | to |\.|;|$)"
)
REQUIRING = re.compile(r"\b(requires?|required|needs?|needed|must have)\b", re.I)
OPTIONAL = re.compile(r"\b(recommended|optional|optionally|can also|alternatively|if the player|if you)\b", re.I)
NOT_QUESTS = {"the", "a", "an", "it", "this", "that", "level", "levels"}
SMALL_WORDS = {"of", "the", "to", "a", "an", "and", "in", "for", "from", "on", "at", "or"}
RATE_RE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*([kK])?\s+(?:experience|xp|exp)\s+(?:per hour|an hour|/\s*h(?:ou)?r?)\b(?:\s+(?:at|from)\s+(?:level\s+)?(\d{1,2})\b)?",
    re.I,
)


def _looks_like_quest(name: str) -> bool:
    words = name.split()
    return 1 <= len(words) <= 8 and all(w[0].isupper() or w[0].isdigit() or w.lower() in SMALL_WORDS for w in words)


def prose_rates(paragraphs: list[str]) -> list[tuple[int, int | None]]:
    """(xp per hour, level or None) pairs from sentences like 'around 40,000 experience per hour at level 82'."""
    out: list[tuple[int, int | None]] = []
    for paragraph in paragraphs:
        for m in RATE_RE.finditer(paragraph):
            amount = float(m.group(1).replace(",", "")) * (1000 if m.group(2) else 1)
            if 1_000 <= amount <= MAX_PLAUSIBLE_XP:
                out.append((int(amount), int(m.group(3)) if m.group(3) else None))
    return out
SKIP_TABLE_CLASSES = {"equipment", "inventorytable", "navbox", "infobox"}
MAX_GROUPS_PER_TABLE = 4
MAX_PLAUSIBLE_XP = 3_000_000


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text) if s]


def _plain(sentence: str) -> str:
    return re.sub(r"\([^)]*\)", " ", sentence)


def prose_requirements(paragraphs: list[str]) -> tuple[dict[str, int], list[str]]:
    """Skill levels and quests that paragraphs state as requirements (parenthetical and optional text ignored)."""
    levels: dict[str, int] = {}
    quests: list[str] = []
    for paragraph in paragraphs:
        for sentence in _sentences(paragraph):
            plain = _plain(sentence)
            if OPTIONAL.search(plain):
                continue
            if REQUIRING.search(plain):
                for skill, level in extract_skill_levels(plain).items():
                    levels[skill] = max(levels.get(skill, 0), level)
            for m in QUEST_RE.finditer(plain):
                name = clean_text(m.group(1)).strip(" .,;")
                if name.lower() not in NOT_QUESTS and _looks_like_quest(name) and name not in quests:
                    quests.append(name)
    return levels, quests


def _split_header(rows: list[list[dict[str, Any]]]) -> tuple[list[list[dict[str, Any]]], list[list[dict[str, Any]]]]:
    n = 0
    for row in rows:
        if row and all(cell["th"] for cell in row):
            n += 1
        else:
            break
    return rows[:n], rows[n:]


def _columns(head: list[list[dict[str, Any]]]) -> list[dict[str, Any]]:
    width = max((len(r) for r in head), default=0)
    cols: list[dict[str, Any]] = []
    for j in range(width):
        infos: list[dict[str, Any]] = []
        for row in head:
            if j < len(row) and not any(row[j] is seen for seen in infos):
                infos.append(row[j])
        cols.append({
            "label": " ".join(i["text"] for i in infos if i["text"]),
            "top": infos[0] if infos else None,
            "skills": [s for i in infos for s in i["skills"]],
        })
    return cols


def _pick(cols: list[dict[str, Any]], include: re.Pattern[str], skill: str, exclude: re.Pattern[str] | None = None) -> list[int]:
    """One column per top-level header group: the one that belongs to `skill`, else the first."""
    groups: dict[int, list[int]] = {}
    for j, col in enumerate(cols):
        if include.search(col["label"]) and not (exclude and exclude.search(col["label"])):
            groups.setdefault(id(col["top"]), []).append(j)
    picked = []
    for idxs in groups.values():
        matching = [j for j in idxs if skill in cols[j]["skills"]]
        picked.append((matching or idxs)[0])
    return sorted(picked)


def _variant(col: dict[str, Any]) -> str:
    top = col["top"]["text"] if col["top"] else ""
    text = clean_text(re.sub(r"[()\[\]]", " ", XP_RE.sub("", top))).strip(" -–:/")
    if not text and col["top"]:
        text = ", ".join(col["top"].get("icons", []))  # icon-only header, e.g. a chinchompa type
    return text


def _tables_in(elements: list[Tag]) -> list[Tag]:
    out: list[Tag] = []
    for el in elements:
        for table in ([el] if el.name == "table" else el.find_all("table")):
            if not SKIP_TABLE_CLASSES.intersection(table.get("class") or []):
                out.append(table)
    return out


def _cell(row: list[dict[str, Any]], j: int | None) -> str:
    return row[j]["text"] if j is not None and j < len(row) else ""


def parse_training_page(html: str, skill: str, page_url: str) -> tuple[list[dict[str, Any]], list[str]]:
    soup = soup_of(html)
    sections = split_sections(soup)
    warnings: list[str] = []
    methods: list[dict[str, Any]] = []

    for idx, sec in enumerate(sections):
        m = LEVELS_RE.match(sec["title"])
        if not m:
            continue
        numbers = [int(n) for n in re.findall(r"\d+", m.group(1))]
        lo = numbers[0]
        hi = max(numbers[1:]) if len(numbers) > 1 else None
        name = clean_text(m.group(2)) or sec["title"]

        elements = list(sec["elements"])
        for later in sections[idx + 1:]:
            if later["level"] <= sec["level"] or LEVELS_RE.match(later["title"]):
                break
            elements.extend(later["elements"])
        paragraphs = [text_of(e) for e in elements if e.name == "p" and text_of(e)]
        req_levels, req_quests = prose_requirements(paragraphs)
        notes = " ".join(paragraphs)[:300]
        anchor = sec.get("id")
        url = page_url + (f"#{urllib.parse.quote(anchor, safe='_-:.,()')}" if anchor else "")

        table_no = 0
        before = len(methods)
        for table in _tables_in(elements):
            head, body = _split_header(expand_table(table))
            if not head or not body:
                continue
            cols = _columns(head)
            xp_cols = [
                j for j in _pick(cols, XP_RE, skill, SKIP_RE)
                if not cols[j]["skills"] or skill in cols[j]["skills"]  # drop other skills' XP columns (Smithing XP/h in a Mining table)
            ]
            if not xp_cols:
                continue
            table_no += 1
            j_level = next(iter(_pick(cols, LEVEL_RE, skill, XP_RE)), None)
            j_gp = next(iter(_pick(cols, GP_RE, skill, SKIP_RE)), None)
            for g, j_xp in enumerate(xp_cols[:MAX_GROUPS_PER_TABLE]):
                variant = _variant(cols[j_xp]) if len(xp_cols) > 1 else ""
                if g > 0 and re.fullmatch(r"\d+\s*[–-]\s*\d+", variant):
                    continue  # level-range sub-tables of one method, not separate methods
                series: dict[int, int] = {}
                best_xp, gp_at_best = 0, None
                for row in body:
                    xp = parse_number(_cell(row, j_xp))
                    if xp is None or not 0 < xp <= MAX_PLAUSIBLE_XP:
                        continue
                    level = first_int(_cell(row, j_level)) if j_level is not None else None
                    if level is not None and 1 <= level <= 126:
                        series[level] = int(xp)
                    if xp > best_xp:
                        best_xp = int(xp)
                        gp_at_best = parse_number(_cell(row, j_gp)) if j_gp is not None else None
                if best_xp <= 0:
                    continue
                min_level = max(lo, req_levels.get(skill, 0))
                label = name if not variant else f"{name} ({variant})"
                if table_no > 1:
                    label = f"{label} (table {table_no})"
                skills = [{"skill": skill, "level": min_level}] if min_level > 1 else []
                skills += [{"skill": s, "level": lv} for s, lv in req_levels.items() if s != skill]
                method: dict[str, Any] = {
                    "id": slugify(skill, label, lo),
                    "type": "xp",
                    "skill": skill,
                    "name": label,
                    "min_level": lo,
                    "max_level": hi,
                    "xp_hr": best_xp,
                    "members": True,
                    "requirements": {"skills": skills, "quests": list(req_quests), "diaries": [], "items": [], "other": []},
                    "url": url,
                    "_parent": sec["path"][-1] if sec["path"] else "",
                }
                if series:
                    method["xp_hr_by_level"] = [[lv, xp] for lv, xp in sorted(series.items())]
                if gp_at_best is not None:
                    method["gp_hr"] = int(gp_at_best)
                if notes:
                    method["notes"] = notes
                methods.append(method)

        if len(methods) == before:
            rates = prose_rates(paragraphs)
            if rates:
                series = {lv: xp for xp, lv in rates if lv is not None and 1 <= lv <= 126}
                min_level = max(lo, req_levels.get(skill, 0))
                skills = [{"skill": skill, "level": min_level}] if min_level > 1 else []
                skills += [{"skill": s2, "level": lv} for s2, lv in req_levels.items() if s2 != skill]
                method = {
                    "id": slugify(skill, name, lo), "type": "xp", "skill": skill, "name": name,
                    "min_level": lo, "max_level": hi, "xp_hr": max(xp for xp, _ in rates), "members": True,
                    "requirements": {"skills": skills, "quests": list(req_quests), "diaries": [], "items": [], "other": []},
                    "url": url, "rate_source": "prose", "_parent": sec["path"][-1] if sec["path"] else "",
                }
                if series:
                    method["xp_hr_by_level"] = [[lv, xp] for lv, xp in sorted(series.items())]
                if notes:
                    method["notes"] = notes
                methods.append(method)

    if not methods:
        warnings.append(f"{skill}: no methods with an XP/hr column were found on {page_url}.")
    counts: dict[str, int] = {}
    for meth in methods:
        counts[meth["name"]] = counts.get(meth["name"], 0) + 1
    ordinal: dict[str, int] = {}
    for meth in methods:
        if counts[meth["name"]] > 1:
            ordinal[meth["name"]] = ordinal.get(meth["name"], 0) + 1
            parent = meth.get("_parent") or ""
            meth["name"] = f"{meth['name']} ({parent})" if parent and parent.lower() not in meth["name"].lower() else meth["name"]
    again: dict[str, int] = {}
    for meth in methods:
        again[meth["name"]] = again.get(meth["name"], 0) + 1
    ordinal = {}
    for meth in methods:
        if again[meth["name"]] > 1:
            ordinal[meth["name"]] = ordinal.get(meth["name"], 0) + 1
            meth["name"] = f"{meth['name']} #{ordinal[meth['name']]}"
    for meth in methods:
        meth["id"] = slugify(skill, meth["name"], meth["min_level"])
    seen: dict[str, int] = {}
    for meth in methods:
        seen[meth["id"]] = seen.get(meth["id"], 0) + 1
        if seen[meth["id"]] > 1:
            meth["id"] = f"{meth['id']}-{seen[meth['id']]}"
    for meth in methods:
        meth.pop("_parent", None)
    return methods, warnings
