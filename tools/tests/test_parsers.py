import unittest

from tools.parsers.common import extract_skill_levels, parse_number, slugify
from tools.parsers.items import parse_item_requirements
from tools.parsers.mmg import (
    disambiguation_targets, is_disambiguation, mmg_entry, parse_mmg_index, parse_mmg_method,
)
from tools.parsers.training import parse_training_page
from tools.tests import fixtures as fx


class CommonTests(unittest.TestCase):
    def test_parse_number(self):
        self.assertEqual(parse_number("3,561,172"), 3561172)
        self.assertEqual(parse_number("35.8k"), 35800)
        self.assertEqual(parse_number("-9,000"), -9000)
        self.assertEqual(parse_number("−9,000"), -9000)
        self.assertIsNone(parse_number("Unknown"))
        self.assertEqual(parse_number("13,000 (AFK)"), 13000)

    def test_skill_levels_number_first(self):
        self.assertEqual(extract_skill_levels("requires level 80 Ranged and Defence to equip"), {"Ranged": 80, "Defence": 80})
        self.assertEqual(extract_skill_levels("40 Defence, 60 Magic"), {"Defence": 40, "Magic": 60})

    def test_skill_levels_skill_first(self):
        self.assertEqual(extract_skill_levels("Requires Hitpoints 90 to wear."), {"Hitpoints": 90})
        self.assertEqual(extract_skill_levels("Defence 80+ and Prayer 74+ (for Rigour)"), {"Defence": 80, "Prayer": 74})

    def test_skill_levels_ignore_unrelated_numbers(self):
        self.assertEqual(extract_skill_levels("Bring 28 shark. Magic is optional."), {})
        self.assertEqual(extract_skill_levels("30 kills per hour"), {})

    def test_slugify(self):
        self.assertEqual(slugify("Fishing", "Fly fishing (AFK)", 20), "fishing-fly-fishing-afk-20")


class MmgTests(unittest.TestCase):
    def test_index_rows(self):
        rows, warnings = parse_mmg_index(fx.MMG_INDEX)
        self.assertEqual(warnings, [])
        self.assertEqual(len(rows), 2)
        vork = rows[0]
        self.assertEqual(vork["title"], "Money making guide/Killing Vorkath")
        self.assertEqual(vork["gp_hr"], 3561172)
        self.assertEqual(vork["skills"], [{"skill": "Ranged", "level": 90}])
        self.assertEqual((vork["category"], vork["intensity"], vork["members"]), ("Combat", "High", True))
        self.assertIs(rows[1]["members"], False)

    def test_index_without_table_warns(self):
        rows, warnings = parse_mmg_index("<p>nothing</p>")
        self.assertEqual(rows, [])
        self.assertEqual(len(warnings), 1)

    def test_disambiguation(self):
        self.assertTrue(is_disambiguation(fx.MMG_DISAMBIG))
        self.assertFalse(is_disambiguation(fx.MMG_METHOD))
        targets = disambiguation_targets(fx.MMG_DISAMBIG)
        self.assertEqual([t for t, _ in targets], [
            "Money making guide/Killing Vorkath (Toxic blowpipe)",
            "Money making guide/Killing Vorkath (Dragon hunter crossbow)",
        ])

    def test_method_page(self):
        detail, warnings = parse_mmg_method(fx.MMG_METHOD, "Money making guide/Killing Vorkath (Dragon hunter crossbow)")
        self.assertEqual(warnings, [])
        reqs = detail["requirements"]
        skills = {(s["skill"], s["level"], s.get("kind")) for s in reqs["skills"]}
        self.assertIn(("Ranged", 90, "recommended"), skills)
        self.assertIn(("Defence", 80, "recommended"), skills)
        self.assertIn(("Prayer", 74, "recommended"), skills)
        self.assertEqual(reqs["quests"], ["Dragon Slayer II"])
        self.assertEqual(reqs["items"], ["Dragon hunter crossbow", "Salve amulet"])
        self.assertTrue(any("Construction" in o for o in reqs["other"]))
        self.assertTrue(any("Various others" in o for o in reqs["other"]))
        self.assertEqual(detail["profit"], 3561172)
        self.assertEqual(detail["strategy_url"], "https://oldschool.runescape.wiki/w/Vorkath/Strategies")
        self.assertIn("30 kills per hour", detail["assumption"])
        self.assertEqual(detail["style"], "ranged")

    def test_entry_merges_live_index_values(self):
        rows, _ = parse_mmg_index(fx.MMG_INDEX)
        detail, _ = parse_mmg_method(fx.MMG_METHOD, "t")
        entry = mmg_entry(rows[0], detail, "https://example.test/x")
        self.assertEqual(entry["gp_hr"], 3561172)
        self.assertEqual(entry["category"], "Combat")
        self.assertEqual(entry["id"], "killing-vorkath")
        self.assertEqual(entry["style"], "ranged")
        # Without a detail page the index's own skill column is used, as required skills.
        bare = mmg_entry(rows[0], None, "u")
        self.assertEqual(bare["requirements"]["skills"], [{"skill": "Ranged", "level": 90}])


class TrainingTests(unittest.TestCase):
    def setUp(self):
        self.methods, self.warnings = parse_training_page(fx.TRAINING, "Fishing", "https://example.test/Fishing")
        self.by_name = {m["name"]: m for m in self.methods}

    def test_variants_become_separate_methods(self):
        self.assertIn("Fly fishing (AFK)", self.by_name)
        self.assertIn("Fly fishing (3-tick)", self.by_name)
        afk, tick = self.by_name["Fly fishing (AFK)"], self.by_name["Fly fishing (3-tick)"]
        self.assertEqual(afk["xp_hr_by_level"], [[20, 13000], [30, 25000], [40, 30000]])
        self.assertEqual(tick["xp_hr"], 53000)
        self.assertEqual((afk["min_level"], afk["max_level"]), (20, 58))

    def test_gp_column_and_prose_requirements(self):
        monk = self.by_name["Monkfish"]
        self.assertEqual((monk["min_level"], monk["max_level"]), (62, None))
        self.assertEqual((monk["xp_hr"], monk["gp_hr"]), (35800, 28310))
        self.assertEqual(monk["requirements"]["quests"], ["Swan Song"])
        self.assertEqual(monk["requirements"]["skills"], [{"skill": "Fishing", "level": 62}])
        self.assertIn("Swan Song", monk["notes"])

    def test_rows_without_numbers_are_skipped(self):
        self.assertNotIn("Leechfin", self.by_name)

    def test_ids_are_unique(self):
        ids = [m["id"] for m in self.methods]
        self.assertEqual(len(ids), len(set(ids)))

    def test_empty_page_warns(self):
        methods, warnings = parse_training_page("<p>none</p>", "Mining", "u")
        self.assertEqual(methods, [])
        self.assertEqual(len(warnings), 1)


class ItemTests(unittest.TestCase):
    def test_equip_requirement(self):
        self.assertEqual(parse_item_requirements(fx.ITEM_LEAD), {"Ranged": 80, "Defence": 80})

    def test_crafting_requirement_is_ignored(self):
        self.assertIsNone(parse_item_requirements(fx.ITEM_CRAFT_ONLY))


if __name__ == "__main__":
    unittest.main()
