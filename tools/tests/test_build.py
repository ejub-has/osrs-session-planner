import json
import re
import tempfile
import unittest
import urllib.parse
from pathlib import Path

from tools import build_catalog
from tools.tests.realpages import page
from tools.wikiapi import WikiClient, WikiError

PAGES = {
    "Money making guide": page("mmg_index_excerpt.html"),
    "Money making guide/Killing Vorkath (Dragon hunter crossbow)": page("mmg_method_vorkath_dhcb.html"),
    "Pay-to-play Fishing training": page("training_fishing_excerpt.html"),
    "Dragon boots": page("item_dragon_boots_lead.html"),
    "Masori body (f)": page("item_masori_body_f_lead.html"),
    "Amulet of fury": "<div class='mw-parser-output'><p>The amulet of fury is one of the most powerful amulets.</p></div>",
}


class FakeWiki:
    """Answers MediaWiki API calls from the PAGES table and records every request."""

    def __init__(self, pages=None, revision=1):
        self.pages = dict(pages or PAGES)
        self.revision = revision
        self.calls = []

    def __call__(self, url, headers):
        assert "User-Agent" in headers and "osrs-session-planner" in headers["User-Agent"]
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        self.calls.append(q)
        if q["action"] == "query":
            titles = q["titles"].split("|")
            pages = [
                {"title": t, "lastrevid": self.revision} if t in self.pages else {"title": t, "missing": True}
                for t in titles
            ]
            return 200, {}, json.dumps({"query": {"pages": pages}}).encode()
        if q["action"] == "parse":
            title = q["page"]
            if title not in self.pages:
                return 200, {}, json.dumps({"error": {"code": "missingtitle", "info": "no page"}}).encode()
            return 200, {}, json.dumps({"parse": {"title": title, "revid": self.revision, "text": self.pages[title]}}).encode()
        return 400, {}, b"{}"

    def parse_calls(self):
        return [c["page"] for c in self.calls if c["action"] == "parse"]


def make_client(fake):
    return WikiClient(fetch=fake, min_interval=0, sleep=lambda s: None)


class BuildTests(unittest.TestCase):
    def run_build(self, out, fake, *extra):
        argv = ["--out", str(out), "--skills", "Fishing,Slayer", "--min-gp", "1", "--min-xp", "1", *extra]
        return build_catalog.main(argv, client=make_client(fake))

    def test_full_build_writes_catalog(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            rc = self.run_build(out, FakeWiki(), "--mode", "full")
            self.assertEqual(rc, 0)
            cat = json.loads((out / "catalog.json").read_text())
            self.assertEqual(cat["meta"]["source"], "wiki")
            self.assertEqual(len(cat["gp"]), 7)
            self.assertEqual([g["gp_hr"] for g in cat["gp"]], sorted((g["gp_hr"] for g in cat["gp"]), reverse=True))
            by = {g["name"]: g for g in cat["gp"]}
            vork = by["Killing Vorkath (Dragon hunter crossbow)"]
            self.assertEqual(vork["requirements"]["quests"], ["Dragon Slayer II"])  # from the method page
            self.assertEqual(vork["strategy_url"], "https://oldschool.runescape.wiki/w/Vorkath/Strategies")
            self.assertEqual(vork["category"], "Combat")
            # Guides whose page is missing from the (fake) wiki still appear, with the index's own skills.
            self.assertEqual(by["Opening sinister chests"]["requirements"]["skills"][0], {"skill": "Agility", "level": 49})
            fishing = [x for x in cat["xp"] if x["skill"] == "Fishing"]
            self.assertEqual(len(fishing), 9)
            self.assertTrue(any("Slayer" in w for w in cat["meta"]["warnings"]))  # no Slayer page in the fake wiki
            report = json.loads((out / "build-report.json").read_text())
            self.assertTrue(report["ok"])

    def test_second_run_reuses_cache_when_revisions_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            first = FakeWiki()
            self.run_build(out, first, "--mode", "full")
            second = FakeWiki()
            self.run_build(out, second, "--mode", "full")
            # Only the index page (always live, for fresh prices) is parsed again.
            self.assertEqual(second.parse_calls().count("Money making guide"), 1)
            self.assertNotIn("Pay-to-play Fishing training", second.parse_calls())
            self.assertNotIn("Money making guide/Killing Vorkath (Dragon hunter crossbow)", second.parse_calls())

    def test_changed_revision_refetches(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            self.run_build(out, FakeWiki(revision=1), "--mode", "full")
            later = FakeWiki(revision=2)
            self.run_build(out, later, "--mode", "full")
            self.assertIn("Pay-to-play Fishing training", later.parse_calls())

    def test_results_from_an_older_parser_are_parsed_again(self):
        import tools.build_catalog as bc

        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            self.run_build(out, FakeWiki(), "--mode", "full")
            cache = json.loads((out / "build-cache.json").read_text())
            self.assertTrue(all(e["v"] == bc.PARSER_VERSION for e in cache.values()))
            for e in cache.values():
                e["v"] = bc.PARSER_VERSION - 1
            (out / "build-cache.json").write_text(json.dumps(cache))
            later = FakeWiki()
            self.run_build(out, later, "--mode", "full")
            self.assertIn("Pay-to-play Fishing training", later.parse_calls())

    def test_gp_mode_keeps_existing_xp(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            self.run_build(out, FakeWiki(), "--mode", "full")
            before = json.loads((out / "catalog.json").read_text())
            changed = dict(PAGES)
            changed["Money making guide"] = re.sub(r'data-sort-value="17789349[^"]*"', 'data-sort-value="19000000"', PAGES["Money making guide"])
            self.run_build(out, FakeWiki(changed), "--mode", "gp")
            after = json.loads((out / "catalog.json").read_text())
            self.assertEqual(after["xp"], before["xp"])
            self.assertEqual(after["gp"][0]["gp_hr"], 19000000)
            self.assertNotEqual(before["gp"][0]["gp_hr"], 19000000)
            self.assertEqual(after["meta"]["mode"], "gp")

    def test_too_few_methods_leaves_files_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "catalog.json").write_text('{"keep":"me"}')
            empty = {"Money making guide": "<p>layout changed</p>"}
            rc = build_catalog.main(
                ["--out", str(out), "--mode", "full", "--skills", "Fishing"], client=make_client(FakeWiki(empty))
            )
            self.assertEqual(rc, 1)
            self.assertEqual(json.loads((out / "catalog.json").read_text()), {"keep": "me"})
            self.assertFalse(json.loads((out / "build-report.json").read_text())["ok"])

    def test_gear_audit_reports_disagreements_without_overwriting(self):
        doc = build_catalog.build_gear_document("2026-12-03")
        item = next(i for s in doc["styles"].values() for items in s["slots"].values() for i in items if i["name"] == "Masori body (f)")
        item["reqs"] = [{"skill": "Ranged", "level": 70}, {"skill": "Defence", "level": 80}]  # wrong on purpose
        wiki = build_catalog.CachedWiki(make_client(FakeWiki()), {})
        report = build_catalog.audit_gear(wiki, doc)
        self.assertEqual([c["item"] for c in report["disagreements"]], ["Masori body (f)"])
        self.assertEqual(report["disagreements"][0]["wiki"], {"Ranged": 80, "Defence": 80})
        self.assertEqual({r["skill"]: r["level"] for r in item["reqs"]}, {"Ranged": 70, "Defence": 80})  # curated value kept
        self.assertEqual(item["reqs_source"], "curated")
        self.assertIn("Twisted bow", report["missing_pages"])
        boots = next(i for st in doc["styles"].values() for items in st["slots"].values() for i in items if i["name"] == "Dragon boots")
        self.assertEqual(boots["reqs_source"], "wiki-confirmed")
        # A lead with no level agrees with a curated item that has none; it is not flagged for review.
        self.assertIn("Amulet of fury", report["no_requirement_stated"])
        self.assertNotIn("Amulet of fury", report["unparsed"])

    def test_slayer_task_summary_is_built(self):
        pages = dict(PAGES)
        pages["Slayer training"] = page("slayer_task_summary_excerpt.html")
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            self.assertEqual(self.run_build(out, FakeWiki(pages), "--mode", "full"), 0)
            cat = json.loads((out / "catalog.json").read_text())
            slayer = {x["name"]: x for x in cat["xp"] if x["skill"] == "Slayer"}
            self.assertEqual(slayer["Abyssal demons (Magic)"]["xp_hr"], 80000)
            self.assertIn("Slayer", cat["meta"]["skills"])
            self.assertFalse(any("Slayer" in w for w in cat["meta"]["warnings"]))


class ClientTests(unittest.TestCase):
    def test_throttle_spaces_requests(self):
        sleeps, now = [], [0.0]
        client = WikiClient(
            fetch=lambda u, h: (200, {}, b'{"ok": true}'), min_interval=1.0,
            sleep=lambda s: (sleeps.append(s), now.__setitem__(0, now[0] + s)), clock=lambda: now[0],
        )
        client.get_json({"action": "query"})
        client.get_json({"action": "query"})
        self.assertEqual(len(sleeps), 1)
        self.assertAlmostEqual(sleeps[0], 1.0)

    def test_maxlag_is_retried(self):
        responses = [
            (200, {}, json.dumps({"error": {"code": "maxlag", "info": "lagged"}}).encode()),
            (200, {}, b'{"ok": true}'),
        ]
        client = WikiClient(fetch=lambda u, h: responses.pop(0), min_interval=0, sleep=lambda s: None)
        self.assertEqual(client.get_json({"action": "query"}), {"ok": True})

    def test_429_honours_retry_after_then_gives_up(self):
        sleeps = []
        client = WikiClient(
            fetch=lambda u, h: (429, {"retry-after": "7"}, b""), min_interval=0,
            sleep=sleeps.append, max_attempts=3,
        )
        with self.assertRaises(WikiError):
            client.get_json({"action": "query"})
        self.assertIn(7.0, sleeps)

    def test_api_error_raises(self):
        client = WikiClient(
            fetch=lambda u, h: (200, {}, b'{"error": {"code": "badvalue", "info": "nope"}}'), min_interval=0, sleep=lambda s: None
        )
        with self.assertRaises(WikiError):
            client.get_json({"action": "query"})

    def test_revisions_follow_redirects_and_batch(self):
        calls = []

        def fetch(url, headers):
            calls.append(url)
            body = {"query": {
                "redirects": [{"from": "Old", "to": "New"}],
                "pages": [{"title": "New", "lastrevid": 9}, {"title": "Gone", "missing": True}],
            }}
            return 200, {}, json.dumps(body).encode()

        client = WikiClient(fetch=fetch, min_interval=0, sleep=lambda s: None)
        self.assertEqual(client.revisions(["Old", "Gone"]), {"Old": 9, "Gone": None})
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
