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
    return re.sub(r"\s+", " ", value.replace(" ", " ")).strip()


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
