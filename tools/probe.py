"""One-off diagnostics for a CI runner: browser-access (CORS) checks and raw page fixtures.

    python tools/probe.py --out probe-out

Writes report.json (status, CORS header and body prefix for each upstream), plus fixtures/*.json
containing the rendered HTML of the wiki pages the parsers are built against. The probe workflow
pushes this folder to the `probe-results` branch so parser tests can use real pages.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.wikiapi import USER_AGENT, WikiClient, default_fetch  # noqa: E402

ORIGIN = "https://ejub-has.github.io"
TARGETS = {
    "hiscores_json": "https://secure.runescape.com/m=hiscore_oldschool/index_lite.json?player=Zezima",
    "hiscores_csv": "https://secure.runescape.com/m=hiscore_oldschool/index_lite.ws?player=Zezima",
    "prices_latest": "https://prices.runescape.wiki/api/v1/osrs/latest?id=4151",
    "wiki_api": "https://oldschool.runescape.wiki/api.php?action=query&meta=siteinfo&format=json&origin=*",
}
FIXTURE_PAGES = [
    "Money making guide",
    "Money making guide/Killing Vorkath",
    "Money making guide/Killing Vorkath (Dragon hunter crossbow)",
    "Money making guide/Crafting steam runes",
    "Money making guide/Opening sinister chests",
    "Money making guide/Making mahogany planks (max efficiency)",
    "Money making guide/Killing the Thermonuclear smoke devil",
    "Pay-to-play Fishing training",
    "Pay-to-play Woodcutting training",
    "Pay-to-play Mining training",
    "Pay-to-play Agility training",
    "Pay-to-play Farming training",
    "Pay-to-play Ranged training",
    "Pay-to-play Magic training",
    "Pay-to-play Slayer training",
    "Slayer training",
    "Vorkath/Strategies",
    "Masori body (f)",
    "Dragon boots",
    "Twisted bow",
    "Seeds",
]


def slug(title: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in title).strip("_").lower()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="probe-out")
    args = ap.parse_args()
    out = Path(args.out)
    (out / "fixtures").mkdir(parents=True, exist_ok=True)

    report: dict[str, dict] = {}
    for name, url in TARGETS.items():
        headers = {"User-Agent": USER_AGENT, "Origin": ORIGIN, "Accept": "*/*"}
        try:
            status, hdrs, body = default_fetch(url, headers)
            report[name] = {
                "url": url,
                "status": status,
                "access_control_allow_origin": hdrs.get("access-control-allow-origin"),
                "content_type": hdrs.get("content-type"),
                "bytes": len(body),
                "body_prefix": body[:700].decode("utf-8", "replace"),
            }
            if name.startswith("hiscores") and status == 200:
                (out / f"{name}.txt").write_bytes(body)
        except Exception as err:  # noqa: BLE001 (diagnostic tool: record everything)
            report[name] = {"url": url, "error": f"{type(err).__name__}: {err}"}
        print(f"{name}: {report[name].get('status', report[name].get('error'))} "
              f"ACAO={report[name].get('access_control_allow_origin')}")

    client = WikiClient()
    for title in FIXTURE_PAGES:
        try:
            page = client.parse_page(title)
        except Exception as err:  # noqa: BLE001
            print(f"fixture {title}: {err}")
            report[f"fixture:{title}"] = {"error": str(err)}
            continue
        if page is None:
            print(f"fixture {title}: page does not exist")
            report[f"fixture:{title}"] = {"missing": True}
            continue
        (out / "fixtures" / f"{slug(title)}.json").write_text(json.dumps(page), encoding="utf-8")
        report[f"fixture:{title}"] = {"revid": page["revid"], "chars": len(page["html"])}
        print(f"fixture {title}: {len(page['html'])} chars")

    # Lead paragraphs of every gear item, so requirement wording can be reviewed offline (no HTML parser needed here).
    try:
        from tools.gear_ladders import build_gear_document

        doc = build_gear_document("probe")
        names = sorted({i["name"] for st in doc["styles"].values() for items in st["slots"].values() for i in items})
        leads: dict[str, list[str] | None] = {}
        for name in names:
            page = client.parse_page(name, section=0)
            leads[name] = None if page is None else re.findall(r"<p>.*?</p>", page["html"], flags=re.S)[:3]
        (out / "gear_leads.json").write_text(json.dumps(leads), encoding="utf-8")
        print(f"gear leads: {sum(1 for v in leads.values() if v)}/{len(names)} pages")
    except Exception as err:  # noqa: BLE001
        print(f"gear leads failed: {err}")

    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
