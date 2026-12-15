"""Headless browser check with mocked hiscores and a synthetic demo catalog.

Usage: python3 tests/e2e/run_e2e.py [output_dir]

The demo catalog is generated here and is NOT wiki data; it only exercises the interface.
Requires playwright (python) and a Chrome/Chromium binary.
"""
from __future__ import annotations

import functools
import http.server
import json
import re
import shutil
import socketserver
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "tests" / "e2e" / "out"
OUT.mkdir(parents=True, exist_ok=True)

LEVELS = {
    "Attack": 85, "Defence": 80, "Strength": 90, "Hitpoints": 88, "Ranged": 82, "Prayer": 70,
    "Magic": 78, "Cooking": 60, "Woodcutting": 55, "Fletching": 50, "Fishing": 62, "Firemaking": 58,
    "Crafting": 61, "Smithing": 65, "Mining": 71, "Herblore": 66, "Agility": 60, "Thieving": 64,
    "Slayer": 72, "Farming": 68, "Runecraft": 40, "Hunter": 55, "Construction": 60, "Sailing": 1,
}


def xp_for_level(level: int) -> int:
    points = 0
    for lv in range(1, level):
        points += int(lv + 300 * 2 ** (lv / 7))
    return points // 4


def hiscores_payload() -> dict:
    skills = [{"id": 0, "name": "Overall", "rank": 123456, "level": sum(LEVELS.values()), "xp": 40000000}]
    for i, (name, level) in enumerate(LEVELS.items(), start=1):
        # Halfway through the level, so time-to-next-level figures are realistic.
        xp = (xp_for_level(level) + xp_for_level(level + 1)) // 2
        skills.append({"id": i, "name": name, "rank": 5000 * i, "level": level, "xp": xp})
    return {"skills": skills, "activities": []}


def demo_catalog() -> dict:
    xp = []
    for skill, base in (("Fishing", 9000), ("Mining", 12000), ("Woodcutting", 10000)):
        for n, level in enumerate((1, 15, 30, 45, 60, 75, 90)):
            entry = {
                "id": f"demo-{skill.lower()}-{level}", "type": "xp", "skill": skill,
                "name": f"Demo {skill.lower()} method {n + 1}", "min_level": level,
                "max_level": level + 14 if n < 3 else None,
                "xp_hr": base + n * 7000, "gp_hr": (n - 2) * 9000 if n else None, "members": True,
                "requirements": {"skills": [{"skill": skill, "level": level}],
                                  "quests": ["Demo Quest"] if n == 4 else [], "diaries": [],
                                  "items": ["Demo tool"], "other": []},
                "url": "https://oldschool.runescape.wiki/w/Demo",
            }
            xp.append(entry)
    gp = []
    cats = ["Combat", "Skilling", "Collecting", "Recurring"]
    for n in range(10):
        gp.append({
            "id": f"demo-gp-{n}", "type": "gp", "name": f"Demo money maker {n + 1}",
            "gp_hr": 4_200_000 - n * 330_000, "category": cats[n % 4],
            "intensity": ["Low", "Moderate", "High"][n % 3], "members": True,
            "style": ["melee", "ranged", "magic"][n % 3] if n % 4 == 0 else None,
            "requirements": {
                "skills": [{"skill": "Ranged", "level": 60 + n * 4}, {"skill": "Defence", "level": 40 + n * 5, "kind": "recommended"}],
                "quests": ["Demo Quest"] if n % 3 == 0 else [], "diaries": [], "items": ["Demo supplies"], "other": ["Demo other note"],
            },
            "assumption": "Demo assumption: 30 kills per hour.",
            "url": "https://oldschool.runescape.wiki/w/Demo",
            "strategy_url": "https://oldschool.runescape.wiki/w/Demo/Strategies" if n % 2 == 0 else None,
        })
    return {"meta": {"source": "test-fixture", "generated_at": "2026-12-03T00:00:00Z",
                     "banner": "Test fixture: demo methods with invented numbers. This is not wiki data."},
            "xp": xp, "gp": gp}


def configured_proxy() -> str:
    """hiscoresProxyUrl from js/config.js, so tests never reach the real worker."""
    m = re.search(r'hiscoresProxyUrl:\s*"([^"]*)"', (ROOT / "js" / "config.js").read_text(encoding="utf-8"))
    return m.group(1).rstrip("/") if m else ""


def mock_hiscores(target, status: int = 200, body: str = "") -> None:
    """Answers the direct hiscores URL and the configured proxy with the same response."""
    handler = lambda r: r.fulfill(status=status, content_type="application/json", body=body,
                                  headers={"access-control-allow-origin": "*"})
    target.route("https://secure.runescape.com/**", handler)
    proxy = configured_proxy()
    if proxy:
        target.route(proxy + "/**", handler)
        target.route(proxy + "?**", handler)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401
        pass


def serve() -> tuple[socketserver.TCPServer, int]:
    handler = functools.partial(Quiet, directory=str(ROOT))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def check(cond: bool, message: str, failures: list[str]) -> None:
    print(("ok   " if cond else "FAIL ") + message)
    if not cond:
        failures.append(message)


def main() -> int:
    httpd, port = serve()
    base = f"http://127.0.0.1:{port}/"
    failures: list[str] = []
    errors: list[str] = []
    catalog = json.dumps(demo_catalog())
    hs = json.dumps(hiscores_payload())

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("google-chrome") or "/usr/bin/google-chrome",
                                    args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        page.route("**/data/catalog.json", lambda r: r.fulfill(status=200, content_type="application/json", body=catalog))
        mock_hiscores(page, body=hs)

        page.goto(base + "?rsn=DemoAccount")
        page.wait_for_selector("#account .meta:has-text('Fetched')")
        page.wait_for_selector("table.methods tbody tr")
        check(page.locator(".sk").count() == 24, "skills panel shows 24 skills", failures)
        check(page.locator("table.methods tbody tr").count() == 21, "XP tab lists all 21 demo methods", failures)
        dim = page.locator("tr.is-dim").count()
        check(dim > 0, f"unqualified methods are greyed out ({dim} dimmed)", failures)
        check(page.locator("#banner:not([hidden])").count() == 1, "sample-data banner is shown for non-wiki catalogs", failures)
        page.screenshot(path=str(OUT / "01-xp-desktop.png"))

        first_time = page.locator("table.methods tbody tr").first.locator("td").nth(3).inner_text()
        check("to " in first_time and "done" not in first_time, f"XP rows show the time to the next level ({' '.join(first_time.split())})", failures)
        page.fill("input[data-bind='f.targetLevel']", "80")
        check("to 80" in page.locator("table.methods tbody tr").first.inner_text(), "a target level changes the time column", failures)
        page.fill("input[data-bind='f.targetLevel']", "")

        page.locator("table.methods tbody tr").nth(1).hover()
        check(page.locator(".sk[data-hl]").count() >= 1, "hovering a row highlights its required skills", failures)

        page.get_by_role("button", name="Hide").click()
        check(page.locator("tr.is-dim").count() == 0, "Hide removes methods outside the filters", failures)
        page.get_by_role("button", name="Grey out").click()

        page.fill("#q", "mining")
        check(page.locator("table.methods tbody tr").count() == 7, "search narrows to the 7 mining methods", failures)
        page.fill("#q", "")

        page.locator("label.check:has-text('Within last')").click()
        page.screenshot(path=str(OUT / "02-xp-window.png"))
        page.locator("label.check:has-text('Within last')").click()

        page.get_by_role("tab", name="GP methods").click()
        check(page.locator("table.methods tbody tr").count() == 10, "GP tab lists 10 methods", failures)
        check(page.input_value("#q") == "", "search box is scoped to the GP tab (empty)", failures)
        page.locator("button.name").first.click()
        page.wait_for_selector("#drawer:not([hidden])")
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT / "03-gp-drawer.png"))
        page.keyboard.press("Escape")
        check(page.locator("#drawer:not([hidden])").count() == 0, "Escape closes the drawer", failures)

        page.get_by_role("tab", name="Gear").click()
        page.wait_for_selector(".slot")
        check(page.locator(".item.best").count() >= 5, "gear tab marks the best usable item per slot", failures)
        check(page.locator(".bis-table tbody tr").count() >= 8, "best-in-slot table has one row per slot", failures)
        neck = page.locator(".bis-table tbody tr", has_text="neck").inner_text()
        check("Amulet of torture" in neck and "Amulet of rancour" in neck and "Hitpoints 90 (you 88)" in neck,
              "BiS table names the best usable neck and the next upgrade with its shortfall", failures)
        check(page.locator(".item.dim").count() > 0, "locked gear is greyed out", failures)
        page.screenshot(path=str(OUT / "04-gear.png"), full_page=True)
        page.get_by_role("button", name="Ranged").click()
        check(page.locator(".slot").count() >= 6, "ranged ladder renders", failures)

        page.get_by_role("tab", name="Runs").click()
        page.get_by_role("button", name="Planted just now").click()
        page.get_by_role("button", name="Placed just now").click()
        page.wait_for_selector(".timer")
        check(page.locator(".timer").count() == 2, "farm and birdhouse timers are created", failures)
        page.screenshot(path=str(OUT / "05-runs.png"))
        page.reload()
        page.wait_for_selector("#account .meta:has-text('Fetched')")
        check(page.locator(".timer").count() == 2, "timers survive a reload", failures)

        page.get_by_role("tab", name="XP methods").click()
        page.click("#theme")
        page.screenshot(path=str(OUT / "06-xp-light.png"))

        mobile = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, reduced_motion="reduce")
        m = mobile.new_page()
        m.on("pageerror", lambda e: errors.append(f"mobile pageerror: {e}"))
        m.route("**/data/catalog.json", lambda r: r.fulfill(status=200, content_type="application/json", body=catalog))
        mock_hiscores(m, body=hs)
        m.goto(base + "?rsn=DemoAccount")
        m.wait_for_selector("table.methods tbody tr")
        m.screenshot(path=str(OUT / "07-xp-mobile.png"))
        overflow = m.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1")
        check(not overflow, "no horizontal page overflow on a 390px screen", failures)

        # Proxy saved in the browser: lookups go through it first.
        px_ctx = browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")  # own storage: the saved proxy must not leak
        px = px_ctx.new_page()
        px.route("**/data/catalog.json", lambda r: r.fulfill(status=200, content_type="application/json", body=catalog))
        proxied = []
        px.route("https://proxy.example.test/**", lambda r: (proxied.append(r.request.url), r.fulfill(
            status=200, content_type="application/json", body=hs, headers={"access-control-allow-origin": "*"}))[1])
        px.goto(base)
        px.wait_for_selector("details.conn")
        px.evaluate("document.querySelector('details.conn').open = true")
        px.fill("#proxy-url", "https://proxy.example.test/")
        px.fill("#rsn", "DemoAccount")
        px.click("details.conn button[type=submit]")
        px.wait_for_selector("#account .meta:has-text('via proxy')")
        check(bool(proxied) and "player=DemoAccount" in proxied[0], "a proxy saved under Connection is used for lookups", failures)
        px.screenshot(path=str(OUT / "09-connection.png"))
        px_ctx.close()

        # Real wiki catalog from data/ (not mocked): GP requirements render whole lines.
        real = ctx.new_page()
        real.on("pageerror", lambda e: errors.append(f"real pageerror: {e}"))
        mock_hiscores(real, body=hs)
        real.goto(base + "?rsn=DemoAccount&tab=gp")
        real.wait_for_selector("table.methods tbody tr")
        check(real.locator("#banner:not([hidden])").count() == 0, "no sample banner with the real wiki catalog", failures)
        real.screenshot(path=str(OUT / "10-gp-real.png"))
        real.get_by_role("tab", name="XP methods").click()
        real.wait_for_selector("table.methods tbody tr")
        real.screenshot(path=str(OUT / "11-xp-real.png"))
        real.close()

        # Error path: hiscores not found
        err = ctx.new_page()
        err.route("**/data/catalog.json", lambda r: r.fulfill(status=200, content_type="application/json", body=catalog))
        mock_hiscores(err, status=404)
        err.goto(base + "?rsn=Nobody")
        err.wait_for_selector("#account .error")
        check("No hiscores entry" in err.inner_text("#account .error"), "not-found lookups explain what to check", failures)
        err.screenshot(path=str(OUT / "08-not-found.png"))

        browser.close()
    httpd.shutdown()

    real_errors = [e for e in errors if "favicon" not in e and "404" not in e]
    check(not real_errors, f"no console or page errors ({len(real_errors)} found)", failures)
    for e in real_errors[:8]:
        print("   ", e)
    print(f"\n{len(failures)} failure(s). Screenshots in {OUT}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
