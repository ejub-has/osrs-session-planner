"""Shared helpers for turning wiki HTML into structured data."""
from __future__ import annotations

import re
import urllib.parse
from typing import Any, Iterable

from bs4 import BeautifulSoup, Tag

SKILLS = [
    "Attack", "Defence", "Strength", "Hitpoints", "Ranged", "Prayer", "Magic", "Cooking",
    "Woodcutting", "Fletching", "Fishing", "Firemaking", "Crafting", "Smithing", "Mining",
    "Herblore", "Agility", "Thieving", "Slayer", "Farming", "Runecraft", "Hunter",
    "Construction", "Sailing",
]
_SKILL_ALT = "|".join(SKILLS)
_TOKEN = re.compile(rf"(?P<num>\b\d{{1,3}}\b)|(?P<skill>\b(?:{_SKILL_ALT})\b)|(?P<sep>,|&|\band\b|/)")
_HEADING = re.compile(r"^h[1-6]$")


def clean_text(value: str) -> str:
    value = re.sub(r"\[\s*\d+\s*\]|\[\s*[a-z]\s*\]", "", value)  # footnote markers
    value = re.sub(r"\s+", " ", value.replace("\u00a0", " ")).strip()
    # Link text is joined with spaces, which leaves "( word )" and "word ,"; close those up.
    value = re.sub(r"\s+([,.;:!?)\]])", r"\1", value)
    return re.sub(r"([(\[])\s+", r"\1", value)


def text_of(el: Tag | None) -> str:
    return clean_text(el.get_text(" ", strip=True)) if el is not None else ""


def parse_number(text: str) -> float | None:
    """'3,561,172' -> 3561172, '35.8k' -> 35800, '-9,000' -> -9000. None when no number is present."""
    m = re.search(r"(-|−)?\s*(\d[\d,]*(?:\.\d+)?)\s*([kKmM])?(?![\w])", text or "")
    if not m:
        return None
    value = float(m.group(2).replace(",", ""))
    if m.group(3):
        value *= 1_000 if m.group(3).lower() == "k" else 1_000_000
    if m.group(1):
        value = -value
    return int(value) if value == int(value) else value


def extract_skill_levels(text: str) -> dict[str, int]:
    """Finds 'level 80 Ranged and Defence', '40 Defence, 60 Magic' and 'Defence 80' style mentions."""
    matches = list(_TOKEN.finditer(text or ""))
    found: dict[str, int] = {}

    def gap_ok(a: re.Match[str], b: re.Match[str], limit: int) -> bool:
        gap = text[a.end():b.start()]
        return len(gap) <= limit and not re.search(r"[.;:()\d]", gap)

    i = 0
    while i < len(matches):
        m = matches[i]
        kind = m.lastgroup
        if kind == "num":
            if text[m.end():m.end() + 1] == "%":  # "+1% Magic damage" is a bonus, not a level
                i += 1
                continue
            level = int(m.group("num"))
            j, prev, skills = i + 1, m, []
            while j < len(matches) and matches[j].lastgroup in ("sep", "skill"):
                cur = matches[j]
                if not gap_ok(prev, cur, 14):
                    break
                if cur.lastgroup == "skill":
                    skills.append(cur.group("skill"))
                prev = cur
                j += 1
            if skills and 1 <= level <= 126:
                for s in skills:
                    found[s] = max(found.get(s, 0), level)
                i = j
                continue
        elif kind == "skill" and i + 1 < len(matches) and matches[i + 1].lastgroup == "num" and gap_ok(m, matches[i + 1], 12):
            found[m.group("skill")] = max(found.get(m.group("skill"), 0), int(matches[i + 1].group("num")))
            i += 2
            continue
        i += 1
    return found


def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html or "", "html.parser")


def _heading_of(child: Tag) -> Tag | None:
    if _HEADING.match(child.name or ""):
        return child
    if child.name == "div" and "mw-heading" in (child.get("class") or []):
        return child.find(_HEADING)
    return None


def split_sections(soup: BeautifulSoup) -> list[dict[str, Any]]:
    """Flattens an article into sections: level, title, anchor id, path of parent titles, elements."""
    root = soup.select_one("div.mw-parser-output") or soup
    sections: list[dict[str, Any]] = [{"level": 1, "title": "", "id": None, "path": [], "elements": []}]
    stack: list[tuple[int, str]] = []
    for child in root.children:
        if not isinstance(child, Tag):
            continue
        heading = _heading_of(child)
        if heading is None:
            sections[-1]["elements"].append(child)
            continue
        for junk in heading.select(".mw-editsection"):
            junk.extract()
        level = int(heading.name[1])
        title = clean_text(heading.get_text(" ", strip=True))
        anchor = heading.get("id") or (heading.select_one("[id]") or {}).get("id")
        stack = [s for s in stack if s[0] < level]
        sections.append({"level": level, "title": title, "id": anchor, "path": [t for _, t in stack], "elements": []})
        stack.append((level, title))
    return sections


def element_texts(elements: Iterable[Tag]) -> list[str]:
    """Text of each list item or paragraph in the elements (tables are skipped)."""
    out: list[str] = []
    for el in elements:
        if el.name in ("ul", "ol"):
            out.extend(t for t in (text_of(li) for li in el.find_all("li")) if t)
        elif el.name in ("p", "dl"):
            t = text_of(el)
            if t:
                out.append(t)
        elif el.name == "div" and not el.find("table"):
            t = text_of(el)
            if t and len(t) < 400:
                out.append(t)
    return out


def table_rows(table: Tag) -> tuple[list[str], list[list[Tag]]]:
    """(header texts, body rows as lists of cells). The header is the first row containing <th>."""
    header: list[str] = []
    body: list[list[Tag]] = []
    for tr in table.find_all("tr"):
        ths = tr.find_all("th", recursive=False)
        tds = tr.find_all("td", recursive=False)
        if ths and not tds and not header:
            header = [text_of(th) for th in ths]
        elif tds:
            body.append(tr.find_all(["td", "th"], recursive=False))
    return header, body


def slugify(*parts: object) -> str:
    raw = "-".join(str(p) for p in parts if p not in (None, ""))
    return re.sub(r"[^a-z0-9]+", "-", raw.lower().replace("'", "")).strip("-")


def title_from_href(href: str) -> str | None:
    if not href.startswith("/w/"):
        return None
    return urllib.parse.unquote(href[3:].split("#", 1)[0]).replace("_", " ")


# --------------------------------------------------------------------------------------------------
# Helpers added after checking the parsers against real wiki pages (captured 2026-12-04).
# --------------------------------------------------------------------------------------------------

def first_int(text: str) -> int | None:
    """'90+' -> 90, '1,500+' -> 1500, '70/80' -> 70, 'Decent' -> None."""
    m = re.search(r"\d[\d,]*", text or "")
    return int(m.group(0).replace(",", "")) if m else None


def strip_brackets(text: str) -> str:
    """Removes footnote markers such as '[ n 1 ]' and collapses whitespace."""
    return re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]", " ", text or "")).strip()


def _skill_groups(cell: Tag) -> list[Tag]:
    """<li> items, or <br>-separated lines when the cell has no list, or the cell itself."""
    items = cell.find_all("li")
    if items:
        return items
    pieces = re.split(r"<br\s*/?>", cell.decode_contents(), flags=re.I)
    if len(pieces) > 1:
        return [soup_of(f"<div>{piece}</div>").div for piece in pieces]
    return [cell]


_OPTIONAL_QUALIFIER = re.compile(r"\bfor\b", re.I)


def skills_from_cell(cell: Tag) -> tuple[list[dict[str, Any]], list[str]]:
    """Skill requirements from a Money making guide 'Skills' cell.

    Each group (an <li>, a <br>-separated line, or the whole cell) lists skills followed by free text.
    A group is recommended when its text, ignoring anything in parentheses, says "recommended"; it is
    required when it says "required"; a group with only a "for <thing>" qualifier ("Magic 82 for Magic Imbue")
    is an optional extra and counts as recommended. Any other group is required. Returns (skills, notes);
    notes holds text with no level to attach to, such as "Hitpoints recommended" or "Combat level 90+".
    """
    skills: list[dict[str, Any]] = []
    notes: list[str] = []
    for group in _skill_groups(cell):
        text = text_of(group)
        if not text or re.fullmatch(r"(none|n/a|-)", text, re.I):
            continue
        outside = re.sub(r"\([^)]*\)", " ", text).lower()
        if "recommend" in outside:
            recommended = True
        elif "required" in outside:
            recommended = False
        else:
            recommended = bool(_OPTIONAL_QUALIFIER.search(outside))
        spans = group.select("[data-skill]")
        if not spans:
            notes.append(text)
            continue
        remainder = text
        for span in spans:
            remainder = remainder.replace(text_of(span), " ", 1) if text_of(span) else remainder
        remainder = re.sub(r"^[\s,;&]+|[\s,;&]+$", "", re.sub(r"\s+", " ", remainder))
        qualifier = "" if re.fullmatch(r"(recommended|required)?", remainder, re.I) else remainder
        for span in spans:
            name = span.get("data-skill", "").strip()
            raw_level = span.get("data-level", "")
            level = first_int(raw_level)
            if name not in SKILLS:
                notes.append(f"{name} {raw_level}".strip() + (" (recommended)" if recommended else ""))
                continue
            if level is None or not 1 <= level <= 126:
                notes.append(f"{name} recommended" if recommended else name)
                continue
            entry: dict[str, Any] = {"skill": name, "level": level}
            if recommended:
                entry["kind"] = "recommended"
            extra = qualifier if len(spans) == 1 else ""
            if raw_level and not re.fullmatch(r"\d+\+?", raw_level.strip()):
                extra = f"{raw_level.strip()} {extra}".strip()
            if extra:
                entry["note"] = extra[:120]
            if entry not in skills:
                skills.append(entry)
    return skills, notes


def expand_table(table: Tag) -> list[list[dict[str, Any]]]:
    """Rows of cells with colspan and rowspan applied. A spanning cell is the same dict in every slot it covers."""
    rows: list[list[dict[str, Any]]] = []
    pending: dict[int, tuple[int, dict[str, Any]]] = {}

    def span(value: Any) -> int:
        s = str(value or "1").strip()
        return min(30, max(1, int(s))) if s.isdigit() else 1

    for tr in table.find_all("tr"):
        if tr.find_parent("table") is not table:
            continue  # row belongs to a nested table
        cells = tr.find_all(["th", "td"], recursive=False)
        row: list[dict[str, Any]] = []
        col = idx = 0
        while idx < len(cells) or (pending and col <= max(pending)):
            if col in pending:
                remaining, info = pending[col]
                row.append(info)
                if remaining > 1:
                    pending[col] = (remaining - 1, info)
                else:
                    del pending[col]
                col += 1
                continue
            if idx >= len(cells):
                row.append({"el": None, "icons": [], "text": "", "th": False, "skills": []})
                col += 1
                continue
            el = cells[idx]
            idx += 1
            label = strip_brackets(text_of(el))
            if not label and el.name == "th":
                # Icon-only header cells (a chinchompa type, a ring) are named by their image alt text.
                alts = [i.get("alt", "") for i in el.find_all("img") if not i.find_parent(attrs={"data-skill": True})]
                label = clean_text(" ".join(a.replace("_", " ") for a in alts if a))
            icons = [
                a.get("title", "") for a in el.find_all("a", title=True)
                if not a.find_parent(attrs={"data-skill": True}) and a.get("title")
            ] if el.name == "th" else []
            info = {
                "el": el,
                "icons": icons,
                "text": label,
                "th": el.name == "th",
                "skills": [s.get("data-skill", "") for s in el.select("[data-skill]") if s.get("data-skill") not in ("", "Skills")],
            }
            rowspan = span(el.get("rowspan"))
            for _ in range(span(el.get("colspan"))):
                row.append(info)
                if rowspan > 1:
                    pending[col] = (rowspan - 1, info)
                col += 1
        rows.append(row)
    return rows


def _label_skill_spans(group: Tag) -> Tag:
    """A copy of the group in which each skill icon span reads 'Construction 82+' instead of only '82+'.

    The skill name of a <span data-skill> exists only as an image alt, so plain text loses it. Superscript
    markers such as [boostable] become '(boostable)'.
    """
    copy = soup_of(f"<div>{group.decode_contents()}</div>").div
    for span in copy.select("[data-skill]"):
        name = span.get("data-skill", "").strip()
        level = (span.get("data-level") or "").strip()
        span.replace_with(f" {name} {level} ".replace("  ", " ") if name else f" {level} ")
    for sup in copy.find_all("sup"):
        word = clean_text(re.sub(r"[\[\]]", " ", sup.get_text(" ", strip=True)))
        sup.replace_with(f" ({word}) " if word and not re.fullmatch(r"(?:\w\s*)?\d+|[a-z]", word) else " ")
    return copy


def cell_lines(cell: Tag) -> list[str]:
    """One requirement per <li>, or per <br>-separated line when the cell has no list.

    Inline links and spans never split a line, so 'King's Ransom to use Piety' stays one requirement.
    Skill icon spans are written out with their skill name. 'None', 'N/A' and '-' are dropped.
    """
    out: list[str] = []
    for group in _skill_groups(cell):
        text = text_of(_label_skill_spans(group))
        if text and not re.fullmatch(r"(none|n/a|-)", text, re.I) and text not in out:
            out.append(text)
    return out
