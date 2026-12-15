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
        for sentence in re.split(r"(?<=[.!?])\s+", paragraph):
            if HYPOTHETICAL_RE.search(sentence):
                continue  # "For example, if a run took 5 minutes ... 1,200,000 experience per hour" is arithmetic, not a rate
            out.extend(_sentence_rates(sentence))
    return out


HYPOTHETICAL_RE = re.compile(r"\b(for example|for instance|e\.g\.|if it took|hypothetically|would effectively)\b", re.I)


def _sentence_rates(sentence: str) -> list[tuple[int, int | None]]:
    out: list[tuple[int, int | None]] = []
    for m in RATE_RE.finditer(sentence):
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


CAPTION_RE = re.compile(r"(?:experience\s+)?rates\s+(?:for|of)\s+(.{3,60}?)\s+(?:are|is)\s+(?:shown|listed|given)", re.I)


def table_caption(table: Tag) -> str:
    """Short name of a rate table from its <caption> or the sentence before it ('Experience rates for 1.5-tick
    woodcutting are shown in the table below' -> '1.5-tick woodcutting'). Empty when neither names it."""
    cap = table.find("caption")
    if cap is not None and text_of(cap):
        return text_of(cap)[:60]
    prev = table.find_previous("p")
    if prev is not None:
        m = CAPTION_RE.search(text_of(prev))
        if m:
            return clean_text(m.group(1))
    return ""


# Tables outside "Levels N-M" sections that list one method per row with a level and an XP/hr column, such as the
# Slayer training page's Duradel "Task summary" and Woodcutting's "Experience rates/profit at level 99".
NAME_LABELS = {"assignment", "method", "name", "activity", "task", "monster"}
NOTE_RE = re.compile(r"\b(notes?|recommendation)\b", re.I)
MEMBERS_RE = re.compile(r"\bmembers\b", re.I)
AT_LEVEL_RE = re.compile(r"\bat\s+(?:level\s+)?(\d{1,2})\b", re.I)
VARIANT_RE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*([kK])?(?:\s*[\u2013\u2014-]\s*(\d[\d,]*(?:\.\d+)?)\s*([kK])?)?\s*(?:\(([^)]{1,40})\))?"
)


def _amount(num: str | None, k: str | None) -> float | None:
    if not num:
        return None
    return float(num.replace(",", "")) * (1000 if k else 1)


def rate_variants(text: str) -> list[tuple[int, str]]:
    """'80,000 (Magic) 53,000 (Venator Bow)' -> [(80000, 'Magic'), (53000, 'Venator Bow')];
    '12,500–18,750' -> [(18750, '')] (the upper end of a range, which the wiki lists as the attentive rate)."""
    out: list[tuple[int, str]] = []
    for m in VARIANT_RE.finditer(text or ""):
        low = _amount(m.group(1), m.group(2))
        high = _amount(m.group(3), m.group(4))
        amount = high if high is not None else low
        if amount is None or not 1_000 <= amount <= MAX_PLAUSIBLE_XP:
            continue
        out.append((int(amount), clean_text(m.group(5) or "")))
    return out


def _name_column(cols: list[dict[str, Any]], body: list[list[dict[str, Any]]], taken: set[int]) -> int | None:
    for j, col in enumerate(cols):
        if j in taken:
            continue
        texts = [_cell(r, j) for r in body]
        wordy = [t for t in texts if t and not re.fullmatch(r"[\d,.\s%+\-\u2013]+", t)]
        if body and len(wordy) >= 0.6 * len(body):
            return j
    return None


def _plural_label(name: str, label: str) -> str:
    """'Oak' in a 'Log' column -> 'Oak logs'. Multi-word headers ('Method and infos') are never appended."""
    low = label.strip().lower()
    if not low or " " in low or low in NAME_LABELS or low in name.lower():
        return name
    return f"{name} {low}s"


MAX_NAME = 60


def short_name(text: str) -> str:
    """A cell that describes the method in sentences is named by its first sentence, cut at a word boundary
    ('Using Lvl-1 Enchant to enchant Sapphire jewellery. Assuming ...' -> 'Using Lvl-1 Enchant to enchant Sapphire
    jewellery'). Short cells are returned unchanged."""
    if len(text) <= MAX_NAME:
        return text
    first = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)[0].rstrip(".!? ")
    first = re.split(r",?\s+(?:but|although|as long as|which)\b|\s+\((?:note|requires)", first, maxsplit=1, flags=re.I)[0]
    if len(first) <= MAX_NAME:
        return first
    return first[:MAX_NAME].rsplit(" ", 1)[0].rstrip(",;:") + "..."


def summary_table_methods(sections: list[dict[str, Any]], skill: str, page_url: str,
                          existing: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One XP method per row of a summary table, skipping rows a 'Levels' section already covers."""
    known_names = [m["name"].lower() for m in existing]
    known = " | ".join(known_names)
    out: list[dict[str, Any]] = []
    for sec in sections:
        if LEVELS_RE.match(sec["title"]):
            continue
        at = AT_LEVEL_RE.search(sec["title"])
        anchor = sec.get("id")
        url = page_url + (f"#{urllib.parse.quote(anchor, safe='_-:.,()')}" if anchor else "")
        for table in _tables_in(sec["elements"]):
            head, body = _split_header(expand_table(table))
            if not head or not body:
                continue
            cols = _columns(head)
            j_xp = next(iter(_pick(cols, XP_RE, skill, SKIP_RE)), None)
            j_level = next(iter(_pick(cols, LEVEL_RE, skill, XP_RE)), None)
            if j_xp is None or j_level is None:
                continue
            j_gp = next(iter(_pick(cols, GP_RE, skill, SKIP_RE)), None)
            j_note = next((j for j, c in enumerate(cols) if NOTE_RE.search(c["label"])), None)
            j_mem = next((j for j, c in enumerate(cols) if MEMBERS_RE.search(c["label"])), None)
            taken = {j for j in (j_xp, j_level, j_gp, j_note, j_mem) if j is not None}
            j_name = _name_column(cols, body, taken)
            if j_name is None:
                continue
            for row in body:
                full_text = clean_text(_cell(row, j_name))
                base = short_name(full_text)
                level = first_int(_cell(row, j_level))
                if not base or level is None or not 1 <= level <= 126:
                    continue
                name = _plural_label(base, cols[j_name]["label"])
                if base.lower() in known or name.lower() in known:
                    continue
                # A described row ("Casting High Level Alchemy. You can cast ...") that names a section method.
                if any(len(k) >= 6 and k in full_text.lower() for k in known_names):
                    continue
                variants = rate_variants(_cell(row, j_xp))
                for xp, variant in variants[:MAX_GROUPS_PER_TABLE]:
                    label = f"{name} ({variant})" if variant and len(variants) > 1 else name
                    method: dict[str, Any] = {
                        "id": slugify(skill, label, level),
                        "type": "xp",
                        "skill": skill,
                        "name": label,
                        "min_level": level,
                        "max_level": None,
                        "xp_hr": xp,
                        "members": True,
                        "requirements": {
                            "skills": [{"skill": skill, "level": level}] if level > 1 else [],
                            "quests": [], "diaries": [], "items": [], "other": [],
                        },
                        "url": url,
                        "rate_source": "summary",
                    }
                    if at:
                        method["rate_basis"] = f"at level {at.group(1)}"
                    if j_mem is not None and _cell(row, j_mem).strip() in ("0", "1"):
                        method["members"] = _cell(row, j_mem).strip() == "1"
                    gp = parse_number(_cell(row, j_gp)) if j_gp is not None else None
                    if gp is not None:
                        method["gp_hr"] = int(gp)
                    note = clean_text(_cell(row, j_note)) if j_note is not None else ""
                    if not note and full_text != base:
                        note = full_text
                    if note:
                        method["notes"] = note[:300]
                    if label.lower() not in " | ".join(m["name"].lower() for m in out):
                        out.append(method)
    return out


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
        rate_tables = []
        for table in _tables_in(elements):
            head, body = _split_header(expand_table(table))
            if not head or not body:
                continue
            cols = _columns(head)
            xp_cols = [
                j for j in _pick(cols, XP_RE, skill, SKIP_RE)
                if not cols[j]["skills"] or skill in cols[j]["skills"]  # drop other skills' XP columns (Smithing XP/h in a Mining table)
            ]
            if xp_cols:
                rate_tables.append((table, head, body, cols, xp_cols))
        captions = [table_caption(t) for t, *_ in rate_tables] if len(rate_tables) > 1 else []
        use_captions = len(captions) > 1 and all(captions) and len(set(captions)) == len(captions)
        for table, head, body, cols, xp_cols in rate_tables:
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
                if use_captions:
                    label = f"{label} ({captions[table_no - 1]})"
                elif table_no > 1:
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

    methods.extend(summary_table_methods(sections, skill, page_url, methods))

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
