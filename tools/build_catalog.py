"""Builds data/catalog.json (and audits data/gear.json) from the OSRS Wiki.

    python -m tools.build_catalog --mode full      # everything, fetching only pages whose revision changed
    python -m tools.build_catalog --mode gp        # refresh GP/hr, category and intensity from the index only
    python -m tools.build_catalog --mode gear      # audit gear requirements against the wiki

Safety rails: a build that finds suspiciously few methods leaves the existing files untouched and exits
non-zero, so a wiki layout change can never publish an empty catalog.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .gear_ladders import build_gear_document
from .parsers.items import parse_item_requirements
from .parsers.mmg import (
    MMG_PREFIX, disambiguation_targets, is_disambiguation, is_ironman_only, mmg_entry, parse_mmg_index,
    parse_mmg_method,
)
from .parsers.training import parse_training_page
from .wikiapi import WikiClient, wiki_url

DEFAULT_SKILLS = ["Slayer", "Fishing", "Woodcutting", "Mining", "Agility", "Farming", "Ranged", "Magic"]
INDEX_TITLE = "Money making guide"
MIN_GP, MIN_XP = 20, 10


def training_titles(skill: str) -> list[str]:
    return [f"Pay-to-play {skill} training", f"{skill} training"]


# Bump when a parser changes what it extracts. Cached results carry the version they were parsed with, and a
# result from another version is parsed again, so a fixed parser is never masked by an unchanged wiki revision.
PARSER_VERSION = 3


class CachedWiki:
    """Fetches a page only when its revision and the parser version match the cached parse result."""

    def __init__(self, client: WikiClient, cache: dict[str, Any]) -> None:
        self.client = client
        self.cache = cache
        self.fetched = 0
        self.reused = 0
        self._revs: dict[str, int | None] = {}

    def prime(self, titles: list[str]) -> None:
        wanted = [t for t in titles if t not in self._revs]
        if wanted:
            self._revs.update(self.client.revisions(wanted))

    def get(self, title: str, parse: Callable[[str], Any], section: int | None = None) -> tuple[Any, int | None] | None:
        """Returns (parsed, revid) or None if the page does not exist."""
        key = f"{title}#{section}" if section is not None else title
        self.prime([title])
        revid = self._revs.get(title)
        if revid is None:
            return None
        hit = self.cache.get(key)
        if hit and hit.get("revid") == revid and hit.get("v") == PARSER_VERSION:
            self.reused += 1
            return hit["result"], revid
        page = self.client.parse_page(title, section=section)
        if page is None:
            return None
        self.fetched += 1
        result = parse(page["html"])
        self.cache[key] = {"revid": page["revid"] or revid, "v": PARSER_VERSION, "result": result}
        return result, page["revid"] or revid


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def build_gp(wiki: CachedWiki, full: bool, warnings: list[str], max_pages: int) -> list[dict[str, Any]]:
    index_page = wiki.client.parse_page(INDEX_TITLE)
    if index_page is None:
        warnings.append("Money making guide index page not found.")
        return []
    rows, w = parse_mmg_index(index_page["html"])
    warnings.extend(w)
    if full:
        wiki.prime([r["title"] for r in rows][:max_pages])
    entries: list[dict[str, Any]] = []
    listed = {r["title"] for r in rows}
    for row in rows[:max_pages]:
        if is_ironman_only(row):
            continue
        url = wiki_url(row["title"])
        cached = wiki.cache.get(row["title"])
        detail = None
        if full:
            got = wiki.get(row["title"], lambda html, t=row["title"]: _method_payload(html, t))
            detail = got[0] if got else None
        elif cached:
            detail = cached.get("result")
        if detail and detail.get("variants"):
            # A hub page: replace it with its variants, except those the index already lists as rows of their own.
            for vt, vname in detail["variants"]:
                if vt in listed:
                    continue
                vgot = wiki.get(vt, lambda html, t=vt: _method_payload(html, t)) if full else None
                vdetail = (vgot[0] if vgot else (wiki.cache.get(vt) or {}).get("result"))
                if vdetail and vdetail.get("detail"):
                    vrow = {**row, "title": vt, "name": vname, "gp_hr": vdetail["detail"].get("profit")}
                    entries.append(mmg_entry(vrow, vdetail["detail"], wiki_url(vt), vname))
            continue
        entries.append(mmg_entry(row, detail.get("detail") if detail else None, url))
    for e in entries:
        if e["gp_hr"] is None:
            warnings.append(f"No GP/hr found for {e['name']}.")
    best: dict[str, dict[str, Any]] = {}
    for e in entries:
        if e["gp_hr"] is not None and (e["id"] not in best or e["gp_hr"] > best[e["id"]]["gp_hr"]):
            best[e["id"]] = e
    return sorted(best.values(), key=lambda e: -e["gp_hr"])


def _method_payload(html: str, title: str) -> dict[str, Any]:
    if is_disambiguation(html):
        return {"variants": disambiguation_targets(html)}
    detail, warns = parse_mmg_method(html, title)
    return {"detail": detail, "warnings": warns}


def build_xp(wiki: CachedWiki, skills: list[str], warnings: list[str]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for skill in skills:
        got = None
        used = None
        for title in training_titles(skill):
            wiki.prime([title])
            url = wiki_url(title)
            got = wiki.get(title, lambda html, s=skill, u=url: _training_payload(html, s, u))
            if got:
                used = title
                break
        if not got:
            warnings.append(f"{skill}: no training page found (tried {', '.join(training_titles(skill))}).")
            continue
        payload = got[0]
        warnings.extend(payload["warnings"])
        entries.extend(payload["methods"])
        print(f"  {skill}: {len(payload['methods'])} methods from '{used}'")
    return entries


def _training_payload(html: str, skill: str, url: str) -> dict[str, Any]:
    methods, warns = parse_training_page(html, skill, url)
    return {"methods": methods, "warnings": warns}


def audit_gear(wiki: CachedWiki, doc: dict[str, Any]) -> dict[str, Any]:
    """Compares every curated requirement with the item page lead. Report only: curated values are never overwritten.

    The first real audit (2026-12-04) showed that a lead sentence can omit one of two requirements or mention
    another item's level, so automatic corrections were wrong for some items (for example Ahrim's hood read as
    Magic 1). Disagreements are written to gear-audit.json for a person to adjudicate.
    """
    names = sorted({i["name"] for style in doc["styles"].values() for items in style["slots"].values() for i in items})
    wiki.prime(names)
    report: dict[str, Any] = {"confirmed": 0, "disagreements": [], "unparsed": [], "no_requirement_stated": [],
                              "missing_pages": []}
    parsed: dict[str, dict[str, int] | None] = {}
    for name in names:
        got = wiki.get(name, lambda html: {"reqs": parse_item_requirements(html)}, section=0)
        if got is None:
            report["missing_pages"].append(name)
            parsed[name] = None
        else:
            parsed[name] = got[0]["reqs"]
    for style in doc["styles"].values():
        for items in style["slots"].values():
            for item in items:
                wiki_reqs = parsed.get(item["name"])
                curated = {r["skill"]: r["level"] for r in item["reqs"]}
                if item["name"] in report["missing_pages"]:
                    continue
                if not wiki_reqs:
                    # No level in the lead agrees with a curated item that has none (Amulet of fury, Fire cape);
                    # it is only worth a person's attention when the curated entry does list levels.
                    bucket = report["unparsed"] if curated else report["no_requirement_stated"]
                    if item["name"] not in bucket:
                        bucket.append(item["name"])
                elif curated == wiki_reqs:
                    if item.get("reqs_source") != "wiki-confirmed":
                        report["confirmed"] += 1
                    item["reqs_source"] = "wiki-confirmed"
                elif not any(d["item"] == item["name"] for d in report["disagreements"]):
                    report["disagreements"].append({"item": item["name"], "curated": curated, "wiki": wiki_reqs})
    doc["meta"]["audited_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc["meta"]["audit"] = {k: (v if isinstance(v, int) else len(v)) for k, v in report.items()}
    return report


def main(argv: list[str] | None = None, client: WikiClient | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["full", "gp", "gear"], default="full")
    ap.add_argument("--out", default="data")
    ap.add_argument("--skills", default=",".join(DEFAULT_SKILLS))
    ap.add_argument("--max-pages", type=int, default=1000)
    ap.add_argument("--min-gp", type=int, default=MIN_GP)
    ap.add_argument("--min-xp", type=int, default=MIN_XP)
    args = ap.parse_args(argv)

    out = Path(args.out)
    cache_path = out / "build-cache.json"
    cache = load_json(cache_path, {})
    wiki = CachedWiki(client or WikiClient(), cache)
    warnings: list[str] = []
    catalog_path = out / "catalog.json"
    old = load_json(catalog_path, {})
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if args.mode in ("full", "gp"):
        skills = [s.strip() for s in args.skills.split(",") if s.strip()]
        print("Money making guides...")
        gp = build_gp(wiki, args.mode == "full", warnings, args.max_pages)
        if args.mode == "full":
            print("Training guides...")
            xp = build_xp(wiki, skills, warnings)
        else:
            xp = old.get("xp", []) if old.get("meta", {}).get("source") == "wiki" else []
        if len(gp) < args.min_gp or (args.mode == "full" and len(xp) < args.min_xp):
            print(f"Refusing to write: found {len(gp)} GP and {len(xp)} XP methods "
                  f"(minimums {args.min_gp} and {args.min_xp}). Existing files left untouched.", file=sys.stderr)
            for w in warnings[:30]:
                print("  warning:", w, file=sys.stderr)
            write_json(out / "build-report.json", {"generated_at": now, "ok": False, "gp": len(gp), "xp": len(xp), "warnings": warnings[:200]})
            return 1
        catalog = {
            "meta": {
                "source": "wiki",
                "generated_at": now,
                "mode": args.mode,
                "license": "Content from the Old School RuneScape Wiki, CC BY-NC-SA 3.0",
                "skills": sorted({e["skill"] for e in xp}),
                "counts": {"gp": len(gp), "xp": len(xp)},
                "warnings": warnings[:50],
            },
            "xp": sorted(xp, key=lambda e: (e["skill"], e["min_level"], e["name"])),
            "gp": gp,
        }
        write_json(catalog_path, catalog)
        print(f"Wrote {len(gp)} GP and {len(xp)} XP methods.")

    if args.mode in ("full", "gear"):
        print("Gear audit...")
        doc = build_gear_document(datetime.now(timezone.utc).strftime("%Y-%m-%d"))
        report = audit_gear(wiki, doc)
        write_json(out / "gear.json", doc)
        write_json(out / "gear-audit.json", report)
        print(f"Gear: {report['confirmed']} confirmed, {len(report['disagreements'])} disagree, "
              f"{len(report['unparsed'])} unparsed, {len(report['no_requirement_stated'])} with no stated requirement, "
              f"{len(report['missing_pages'])} missing pages.")

    write_json(cache_path, cache)
    write_json(out / "build-report.json", {
        "generated_at": now, "ok": True, "mode": args.mode, "requests": wiki.client.requests_made,
        "pages_fetched": wiki.fetched, "pages_reused": wiki.reused, "warnings": warnings[:200],
    })
    print(f"Done: {wiki.client.requests_made} wiki requests, {wiki.fetched} pages fetched, {wiki.reused} reused from cache.")
    for w in warnings[:15]:
        print("  warning:", w)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
