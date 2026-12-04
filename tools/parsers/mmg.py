"""Parsers for the Money making guide index and for individual method pages.

The page layout was inspected on 2026-12-03: the index is a sortable table, and each method page has
"Requirements" (Skills, Items, Quest, Other) and "Results" (Profit, Experience gained, Inputs, Outputs)
sections plus a link to the boss strategy page. Everything here degrades to warnings, never exceptions.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .common import (
    clean_text, element_texts, extract_skill_levels, parse_number, slugify, soup_of,
    split_sections, table_rows, text_of, title_from_href,
)

MMG_PREFIX = "Money making guide/"
WIKI_ORIGIN = "https://oldschool.runescape.wiki"


def _col(header: list[str], *keys: str) -> int | None:
    for i, h in enumerate(header):
        low = h.lower()
        if any(k in low for k in keys):
            return i
    return None


def _skills_from_cell(cell: Tag) -> list[dict[str, Any]]:
    spans = cell.select("[data-skill][data-level]")
    if spans:
        return [{"skill": s["data-skill"], "level": int(s["data-level"])} for s in spans if str(s["data-level"]).isdigit()]
    return [{"skill": k, "level": v} for k, v in extract_skill_levels(text_of(cell)).items()]


def _members(text: str) -> bool | None:
    low = text.lower()
    if any(w in low for w in ("free", "f2p")) or low in ("no", "n"):
        return False
    if any(w in low for w in ("member", "p2p")) or low in ("yes", "y"):
        return True
    return None


def parse_mmg_index(html: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Rows of the main guide table. Returns (rows, warnings)."""
    soup = soup_of(html)
    warnings: list[str] = []
    rows: list[dict[str, Any]] = []
    for table in soup.find_all("table"):
        header, body = table_rows(table)
        if not header or _col(header, "profit") is None:
            continue
        i_name = _col(header, "method", "name")
        i_name = 0 if i_name is None else i_name
        i_profit = _col(header, "profit")
        i_skills = _col(header, "skill")
        i_cat = _col(header, "category")
        i_int = _col(header, "intensity")
        i_mem = _col(header, "member", "p2p")
        for cells in body:
            if len(cells) <= max(i_name, i_profit or 0):
                continue
            link = next((a for a in cells[i_name].find_all("a", href=True) if (title_from_href(a["href"]) or "").startswith(MMG_PREFIX)), None)
            if link is None:
                continue
            profit = parse_number(text_of(cells[i_profit]))
            rows.append({
                "title": title_from_href(link["href"]),
                "name": text_of(link) or title_from_href(link["href"])[len(MMG_PREFIX):],
                "gp_hr": profit,
                "skills": _skills_from_cell(cells[i_skills]) if i_skills is not None and i_skills < len(cells) else [],
                "category": text_of(cells[i_cat]) if i_cat is not None and i_cat < len(cells) else None,
                "intensity": text_of(cells[i_int]) if i_int is not None and i_int < len(cells) else None,
                "members": _members(text_of(cells[i_mem])) if i_mem is not None and i_mem < len(cells) else None,
            })
        if rows:
            break
    if not rows:
        warnings.append("Money making guide index: no table with a profit column and guide links was found.")
    return rows, warnings


def is_disambiguation(html: str) -> bool:
    low = html.lower()
    return "may refer to" in low and "disambiguation" in low


def disambiguation_targets(html: str) -> list[tuple[str, str]]:
    """(title, link text) of every guide a disambiguation page points to."""
    soup = soup_of(html)
    out: list[tuple[str, str]] = []
    for a in soup.select("div.mw-parser-output li a[href]"):
        title = title_from_href(a["href"])
        if title and title.startswith(MMG_PREFIX) and (title, text_of(a)) not in out:
            out.append((title, text_of(a)))
    return out


def subtree(sections: list[dict[str, Any]], root: dict[str, Any]) -> list[dict[str, Any]]:
    """The section itself followed by every deeper section that belongs to it."""
    out = [root]
    started = False
    for sec in sections:
        if sec is root:
            started = True
            continue
        if not started:
            continue
        if sec["level"] <= root["level"]:
            break
        out.append(sec)
    return out


def _clean_quest(text: str) -> str:
    text = re.sub(r"^(completion of|completed|completing|complete|the quest)\s+", "", text, flags=re.I)
    return clean_text(re.sub(r"\(.*?\)", "", text)).strip(" .;,")


def _guess_style(skills: list[dict[str, Any]]) -> str | None:
    best = {"ranged": 0, "magic": 0, "melee": 0}
    for s in skills:
        if s["skill"] == "Ranged":
            best["ranged"] = max(best["ranged"], s["level"])
        elif s["skill"] == "Magic":
            best["magic"] = max(best["magic"], s["level"])
        elif s["skill"] in ("Attack", "Strength"):
            best["melee"] = max(best["melee"], s["level"])
    top = max(best.values())
    winners = [k for k, v in best.items() if v == top]
    return winners[0] if top and len(winners) == 1 else None


def parse_mmg_method(html: str, title: str) -> tuple[dict[str, Any], list[str]]:
    """Requirements, profit, assumptions and guide links of one method page."""
    soup = soup_of(html)
    warnings: list[str] = []
    sections = split_sections(soup)

    def find(names: tuple[str, ...], under: str | None = None) -> dict[str, Any] | None:
        for s in sections:
            if s["title"].lower() in names and (under is None or any(p.lower() == under for p in s["path"])):
                return s
        return None

    skills: list[dict[str, Any]] = []
    other: list[str] = []
    s_skills = find(("skills",), "requirements") or find(("skills",))
    if s_skills:
        for text in (t for sec in subtree(sections, s_skills) for t in element_texts(sec["elements"])):
            levels = extract_skill_levels(text)
            recommended = "recommend" in text.lower()
            if levels:
                skills.extend({"skill": k, "level": v, **({"kind": "recommended"} if recommended else {})} for k, v in levels.items())
            else:
                other.append(text)
    else:
        warnings.append(f"{title}: no Skills section found.")

    items: list[str] = []
    s_items = find(("items",), "requirements") or find(("items",))
    if s_items:
        items = [t for sec in subtree(sections, s_items) for t in element_texts(sec["elements"])]
    s_quest = find(("quest", "quests"), "requirements") or find(("quest", "quests"))
    quests = [q for q in (_clean_quest(t) for sec in subtree(sections, s_quest) for t in element_texts(sec["elements"])) if q and q.lower() not in ("none", "n/a")] if s_quest else []
    s_other = find(("other",), "requirements")
    if s_other:
        other.extend(t for sec in subtree(sections, s_other) for t in element_texts(sec["elements"]))

    results = find(("results",))
    profit = None
    xp: list[str] = []
    if results is not None:
        # The figure usually sits under a child heading ("Profit"), so read the whole Results subtree.
        blob = " ".join(text_of(e) for sec in subtree(sections, results) for e in sec["elements"])
        m = re.search(r"Profit[^0-9\-−]{0,40}([\-−]?[\d,]{3,})", blob)
        profit = parse_number(m.group(1)) if m else None
    s_xp = find(("experience gained",))
    if s_xp:
        xp = [t for sec in subtree(sections, s_xp) for t in element_texts(sec["elements"])]
    if profit is None:
        warnings.append(f"{title}: no profit figure found in the Results section.")

    strategy = None
    for a in soup.find_all("a", href=True):
        if "/Strategies" in a["href"] and a["href"].startswith("/w/"):
            strategy = urljoin(WIKI_ORIGIN, a["href"].split("#", 1)[0])
            break

    page_text = text_of(soup)
    assumption = None
    for sentence in re.split(r"(?<=[.!?])\s+", page_text):
        if re.search(r"\b(per hour|an hour|/hr|per trip)\b", sentence, re.I) and re.search(r"\d", sentence) and len(sentence) < 220:
            assumption = sentence.strip()
            break

    return ({
        "requirements": {"skills": skills, "quests": quests, "diaries": [], "items": items, "other": other},
        "profit": profit,
        "xp_notes": xp,
        "assumption": assumption,
        "strategy_url": strategy,
        "style": _guess_style(skills),
    }, warnings)


def mmg_entry(row: dict[str, Any], detail: dict[str, Any] | None, url: str, name: str | None = None) -> dict[str, Any]:
    """Merges an index row (live profit, category, intensity) with a method page's details."""
    detail = detail or {}
    reqs = detail.get("requirements") or {
        "skills": [dict(s, kind="required") for s in row.get("skills", [])], "quests": [], "diaries": [], "items": [], "other": [],
    }
    for s in reqs["skills"]:
        if s.get("kind") == "required":
            s.pop("kind", None)  # required is the default; only "recommended" is written out
    gp = row.get("gp_hr") if row.get("gp_hr") is not None else detail.get("profit")
    entry = {
        "id": slugify(row["title"][len(MMG_PREFIX):] if row["title"].startswith(MMG_PREFIX) else row["title"]),
        "type": "gp",
        "name": name or row["name"],
        "gp_hr": gp,
        "category": row.get("category"),
        "intensity": row.get("intensity"),
        "members": row.get("members"),
        "style": detail.get("style") if (row.get("category") or "").lower() == "combat" else None,
        "requirements": reqs,
        "assumption": detail.get("assumption"),
        "url": url,
        "strategy_url": detail.get("strategy_url"),
    }
    if detail.get("xp_notes"):
        entry["notes"] = "Experience: " + "; ".join(detail["xp_notes"])[:300]
    return entry
