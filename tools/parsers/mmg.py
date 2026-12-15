"""Parsers for the Money making guide index and for individual method pages.

Layouts verified against real pages captured on 2026-12-04:

* The index has one large sortable table (Method, Hourly profit, Skills, Category, Intensity, Members). Skills
  are <span data-skill data-level> elements grouped in <li>; a group containing the word "recommended" is
  recommended, other groups are required. Members is an icon whose alt text is "Members" or "Free-to-play".
* A method page is one <table class="mmg-table"> whose rows alternate a one-cell <th> label (Skills, Items,
  Quest, Other, Results, ...) with a <td> holding the content. The table carries data-default-kph and
  data-default-kph-name (for example 30 / "Kills per hour") naming the rate the profit assumes.

Everything degrades to warnings, never exceptions.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin

from bs4 import Tag

from .common import (
    _skill_groups, cell_lines, clean_text, parse_number, skills_from_cell, slugify, soup_of, text_of, title_from_href,
)

MMG_PREFIX = "Money making guide/"
WIKI_ORIGIN = "https://oldschool.runescape.wiki"


def guide_name(title: str) -> str:
    return title[len(MMG_PREFIX):] if title.startswith(MMG_PREFIX) else title


def _col(header: list[str], *keys: str) -> int | None:
    for i, h in enumerate(header):
        low = h.lower()
        if any(k in low for k in keys):
            return i
    return None


def _members(cell: Tag) -> bool | None:
    img = cell.find("img")
    label = (img.get("alt") if img else "") or text_of(cell)
    low = label.lower()
    if "free" in low:
        return False
    if "member" in low:
        return True
    return None


def split_category(text: str) -> tuple[str | None, str | None]:
    """'Combat/High' -> ('Combat', 'High'); 'Processing' -> ('Processing', None)."""
    text = clean_text(text)
    if not text:
        return None, None
    head, _, tail = text.partition("/")
    return head.strip() or None, tail.strip() or None


def parse_mmg_index(html: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Rows of the main guide table. Returns (rows, warnings)."""
    soup = soup_of(html)
    warnings: list[str] = []
    best: list[dict[str, Any]] = []
    for table in soup.find_all("table"):
        header_cells = table.find("tr")
        if header_cells is None:
            continue
        header = [text_of(th) for th in header_cells.find_all("th", recursive=False)]
        i_profit = _col(header, "hourly profit")
        if i_profit is None:
            continue
        i_name = _col(header, "method")
        i_name = 0 if i_name is None else i_name
        i_skills, i_cat = _col(header, "skill"), _col(header, "category")
        i_int, i_mem = _col(header, "intensity"), _col(header, "member")
        rows: list[dict[str, Any]] = []
        for tr in table.find_all("tr"):
            cells = tr.find_all("td", recursive=False)
            if len(cells) <= max(i_name, i_profit):
                continue
            link = next(
                (a for a in cells[i_name].find_all("a", href=True)
                 if (title_from_href(a["href"]) or "").startswith(MMG_PREFIX)),
                None,
            )
            if link is None:
                continue
            title = title_from_href(link["href"])
            sort_value = cells[i_profit].get("data-sort-value")
            try:
                profit: float | int | None = round(float(sort_value)) if sort_value else parse_number(text_of(cells[i_profit]))
            except ValueError:
                profit = parse_number(text_of(cells[i_profit]))
            skills, notes = skills_from_cell(cells[i_skills]) if i_skills is not None and i_skills < len(cells) else ([], [])
            category, subcategory = split_category(text_of(cells[i_cat])) if i_cat is not None and i_cat < len(cells) else (None, None)
            intensity = text_of(cells[i_int]) if i_int is not None and i_int < len(cells) else ""
            rows.append({
                "title": title,
                "name": guide_name(title),
                "gp_hr": profit,
                "skills": skills,
                "skill_notes": notes,
                "category": category,
                "subcategory": subcategory,
                "intensity": intensity or None,
                "members": _members(cells[i_mem]) if i_mem is not None and i_mem < len(cells) else None,
            })
        if len(rows) > len(best):
            best = rows
    if not best:
        warnings.append("Money making guide index: no table with an 'Hourly profit' column and guide links was found.")
    seen: set[str] = set()
    unique = []
    for row in best:
        if row["title"] not in seen:
            seen.add(row["title"])
            unique.append(row)
    return unique, warnings


def is_ironman_only(row: dict) -> bool:
    """Guides filed under the Ironman category exist only for ironman accounts; this planner is for regular ones."""
    return str(row.get("category") or "").strip().lower() == "ironman"


def is_disambiguation(html: str) -> bool:
    """True for a hub page that only lists guides. A method page (it has an mmg-table) never is one, even if
    its text mentions the word, which happened for a real guide on 2026-12-04."""
    soup = soup_of(html)
    if soup.select_one("table.mmg-table"):
        return False
    if soup.select_one("table.disambig"):
        return True
    first = soup.find("p")
    return bool(first and "may refer to" in text_of(first).lower())


def disambiguation_targets(html: str) -> list[tuple[str, str]]:
    """(title, display name) of every guide a hub page lists. Only the page's own bullet list counts; links in
    navigation boxes further down the page are ignored."""
    soup = soup_of(html)
    out: list[tuple[str, str]] = []
    for a in soup.select("div.mw-parser-output > ul > li a[href]"):
        title = title_from_href(a["href"])
        if title and title.startswith(MMG_PREFIX) and (title, guide_name(title)) not in out:
            out.append((title, guide_name(title)))
    return out


def _lines(cell: Tag) -> list[str]:
    """One string per <li> or <br>-separated line. Inline links never split a requirement."""
    return cell_lines(cell)


_LIST_GAP = re.compile(r"^[\s,;&]*(?:\band\b|\bor\b)?[\s,;&]*$", re.I)


def quest_names(cell: Tag) -> list[str]:
    """Quest and diary names of a 'Quest' cell: per line, the first link plus any links that directly follow it
    in a list ('A, B and C'). Links inside a qualifier ('Lunar Diplomacy for access to Magic Imbue') are not
    quests and are skipped. A line without links is taken as written."""
    out: list[str] = []
    for group in _skill_groups(cell):
        links = group.find_all("a", href=True)
        if not links:
            text = text_of(group)
            if text:
                out.append(text)
            continue
        out.append(clean_text(links[0].get_text(" ", strip=True)))
        for prev, link in zip(links, links[1:]):
            between = ""
            node = prev.next_sibling
            while node is not None and node is not link:
                between += node.get_text(" ") if isinstance(node, Tag) else str(node)
                node = node.next_sibling
            if node is None or not _LIST_GAP.match(between):
                break
            out.append(clean_text(link.get_text(" ", strip=True)))
    return [n for n in out if n]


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
    """Requirements, profit, assumed rate and guide links of one method page."""
    soup = soup_of(html)
    warnings: list[str] = []
    table = soup.select_one("table.mmg-table")
    empty = {"skills": [], "quests": [], "diaries": [], "items": [], "other": []}
    if table is None:
        warnings.append(f"{title}: no mmg-table found.")
        return ({"requirements": empty, "profit": None, "xp": [], "assumption": None, "strategy_url": None, "style": None}, warnings)

    sections: dict[str, list[Tag]] = {}
    label: str | None = None
    results_pair: list[str] | None = None
    profit: float | int | None = None
    xp: list[dict[str, Any]] = []
    for tr in table.find_all("tr"):
        ths, tds = tr.find_all("th", recursive=False), tr.find_all("td", recursive=False)
        if ths and not tds:
            names = [text_of(t).lower() for t in ths]
            if len(ths) == 1:
                label, results_pair = names[0], None
            elif label and label.startswith("results"):
                results_pair = names
            continue
        if ths and tds:  # "Requirements" row: heading cell plus an empty cell
            label, results_pair = text_of(ths[0]).lower(), None
            continue
        if not tds or label is None:
            continue
        if label.startswith("results"):
            if results_pair and results_pair[0].startswith("profit"):
                coin = tds[0].select_one(".coins") or tds[0]
                profit = parse_number(text_of(coin))
                if len(tds) > 1:
                    for line in tds[1].select(".mmg-xpline"):
                        span = line.select_one("[data-skill]")
                        amount = parse_number(text_of(line))
                        if span is not None and amount is not None:
                            xp.append({"skill": span.get("data-skill"), "xp_hr": amount})
            continue
        sections.setdefault(label.split()[0], []).extend(tds)

    skills: list[dict[str, Any]] = []
    other: list[str] = []
    for cell in sections.get("skills", []):
        found, notes = skills_from_cell(cell)
        skills.extend(s for s in found if s not in skills)
        other.extend(notes)
    items = [line for cell in sections.get("items", []) for line in _lines(cell)]
    other.extend(line for cell in sections.get("other", []) for line in _lines(cell))
    quests: list[str] = []
    diaries: list[str] = []
    for cell in sections.get("quest", []) + sections.get("quests", []):
        for name in quest_names(cell):
            if not name or name.lower() in ("none", "n/a"):
                continue
            bucket = diaries if "diary" in name.lower() else quests
            if name not in bucket:
                bucket.append(name)

    if profit is None:
        warnings.append(f"{title}: no profit figure found in the Results rows.")

    strategy = None
    for a in soup.find_all("a", href=True):
        if "/Strategies" in a["href"] and a["href"].startswith("/w/"):
            strategy = urljoin(WIKI_ORIGIN, a["href"].split("#", 1)[0])
            break

    assumption = None
    kph, kph_name = table.get("data-default-kph"), table.get("data-default-kph-name")
    if kph and kph_name:
        assumption = f"Assumes {kph} {kph_name.lower()}"
    else:
        for p in soup.find_all("p", limit=4):
            m = re.search(r"[^.]*\bassumes?\b[^.]*\.", text_of(p), re.I)
            if m:
                assumption = clean_text(m.group(0))[:220]
                break

    return ({
        "requirements": {"skills": skills, "quests": quests, "diaries": diaries, "items": items, "other": other},
        "profit": profit,
        "xp": xp,
        "assumption": assumption,
        "strategy_url": strategy,
        "style": _guess_style(skills),
    }, warnings)


def mmg_entry(row: dict[str, Any], detail: dict[str, Any] | None, url: str, name: str | None = None) -> dict[str, Any]:
    """Merges an index row (live profit, category, intensity, members) with a method page's details."""
    detail = detail or {}
    reqs = detail.get("requirements") or {
        "skills": list(row.get("skills", [])), "quests": [], "diaries": [], "items": [],
        "other": list(row.get("skill_notes", [])),
    }
    if not reqs["skills"] and row.get("skills"):
        reqs = {**reqs, "skills": list(row["skills"])}
    gp = row.get("gp_hr") if row.get("gp_hr") is not None else detail.get("profit")
    entry: dict[str, Any] = {
        "id": slugify(guide_name(row["title"])),
        "type": "gp",
        "name": name or row["name"],
        "gp_hr": gp,
        "category": row.get("category"),
        "subcategory": row.get("subcategory"),
        "intensity": row.get("intensity"),
        "members": row.get("members"),
        "style": detail.get("style") if (row.get("category") or "").lower() == "combat" else None,
        "requirements": reqs,
        "assumption": detail.get("assumption"),
        "url": url,
        "strategy_url": detail.get("strategy_url"),
    }
    if detail.get("xp"):
        entry["notes"] = "Experience per hour: " + ", ".join(f"{x['skill']} {x['xp_hr']:,}" for x in detail["xp"])
    return entry
