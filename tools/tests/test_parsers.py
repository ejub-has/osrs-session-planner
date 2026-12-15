import json
import unittest

from bs4 import BeautifulSoup

from tools.parsers.common import expand_table, extract_skill_levels, first_int, parse_number, slugify
from tools.parsers.items import parse_item_requirements
from tools.parsers.mmg import (
    disambiguation_targets, is_disambiguation, mmg_entry, parse_mmg_index, parse_mmg_method, split_category,
)
from tools.parsers.training import LEVELS_RE, parse_training_page, prose_requirements
from tools.tests.realpages import page


def by_name(items):
    return {i["name"]: i for i in items}


class CommonTests(unittest.TestCase):
    def test_parse_number(self):
        self.assertEqual(parse_number("3,561,172"), 3561172)
        self.assertEqual(parse_number("35.8k"), 35800)
        self.assertEqual(parse_number("-9,000"), -9000)
        self.assertEqual(parse_number("−9,000"), -9000)
        self.assertIsNone(parse_number("Unknown"))
        self.assertIsNone(parse_number("N/A"))
        self.assertEqual(parse_number("13,000 (AFK)"), 13000)

    def test_first_int(self):
        self.assertEqual([first_int(x) for x in ("90+", "1,500+", "70/80", "57 or 85", "Decent")], [90, 1500, 70, 57, None])

    def test_skill_levels(self):
        self.assertEqual(extract_skill_levels("requires level 80 Ranged and Defence to equip"), {"Ranged": 80, "Defence": 80})
        self.assertEqual(extract_skill_levels("40 Defence, 60 Magic"), {"Defence": 40, "Magic": 60})
        self.assertEqual(extract_skill_levels("Requires Hitpoints 90 to wear."), {"Hitpoints": 90})
        self.assertEqual(extract_skill_levels("requires level 47 Fishing and level 44 Hunter (both unboostable)"), {"Fishing": 47, "Hunter": 44})
        self.assertEqual(extract_skill_levels("Bring 28 shark. Magic is optional."), {})

    def test_slugify(self):
        self.assertEqual(slugify("Fishing", "Fly fishing (AFK)", 20), "fishing-fly-fishing-afk-20")

    def test_expand_table_applies_spans(self):
        html = ("<table><tr><th rowspan='2'>Level</th><th colspan='2'>XP/h</th></tr>"
                "<tr><th>A</th><th>B</th></tr><tr><td>5</td><td>1</td><td>2</td></tr></table>")
        grid = expand_table(BeautifulSoup(html, "html.parser").table)
        self.assertEqual([[c["text"] for c in row] for row in grid], [["Level", "XP/h", "XP/h"], ["Level", "A", "B"], ["5", "1", "2"]])
        self.assertIs(grid[0][1], grid[0][2])  # a spanning cell is one object


class MmgIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.warnings = parse_mmg_index(page("mmg_index_excerpt.html"))
        cls.by = by_name(cls.rows)

    def test_rows_and_columns(self):
        self.assertEqual(self.warnings, [])
        self.assertEqual(len(self.rows), 7)
        row = self.by["The Fractured Archive (Duo)"]
        self.assertEqual(row["title"], "Money making guide/The Fractured Archive (Duo)")
        self.assertEqual(row["gp_hr"], 17789349)
        self.assertEqual((row["category"], row["subcategory"], row["intensity"], row["members"]), ("Combat", "High", "High", True))

    def test_free_to_play_icon(self):
        self.assertIs(self.by["Smithing rune items (Player-to-player trading)"]["members"], False)

    def test_all_recommended_group(self):
        skills = self.by["The Fractured Archive (Duo)"]["skills"]
        self.assertEqual(len(skills), 7)
        self.assertTrue(all(s.get("kind") == "recommended" for s in skills))

    def test_parenthesised_recommendation_does_not_taint_required_skill(self):
        skills = {s["skill"]: s for s in self.by["Crafting steam runes"]["skills"]}
        self.assertNotIn("kind", skills["Runecraft"])
        self.assertEqual(skills["Runecraft"]["level"], 19)
        self.assertIn("Colossal pouch", skills["Runecraft"]["note"])

    def test_for_qualifier_is_optional(self):
        skills = {s["skill"]: s for s in self.by["Crafting steam runes"]["skills"]}
        self.assertEqual(skills["Magic"], {"skill": "Magic", "level": 82, "kind": "recommended", "note": "for Magic Imbue"})
        self.assertEqual(skills["Firemaking"]["kind"], "recommended")
        self.assertEqual(skills["Agility"]["level"], 60)  # "60+" keeps the number

    def test_br_separated_lines(self):
        skills = self.by["Opening sinister chests"]["skills"]
        self.assertEqual(skills, [{"skill": "Agility", "level": 49}, {"skill": "Magic", "level": 58, "kind": "recommended"}])

    def test_none_and_non_skill_entries(self):
        self.assertEqual(self.by["Making mahogany planks (max efficiency)"]["skills"], [])
        smoke = self.by["Killing the Thermonuclear smoke devil"]
        self.assertEqual(smoke["skills"], [{"skill": "Slayer", "level": 93}, {"skill": "Magic", "level": 94}])
        self.assertIn("Combat level 90+", smoke["skill_notes"])

    def test_index_without_table_warns(self):
        rows, warnings = parse_mmg_index("<p>nothing</p>")
        self.assertEqual(rows, [])
        self.assertEqual(len(warnings), 1)

    def test_split_category(self):
        self.assertEqual(split_category("Skilling/Hunter, Crafting"), ("Skilling", "Hunter, Crafting"))
        self.assertEqual(split_category("Processing"), ("Processing", None))
        self.assertEqual(split_category(""), (None, None))

    def test_disambiguation_page(self):
        html = page("mmg_disambiguation_vorkath.html")
        self.assertTrue(is_disambiguation(html))
        self.assertFalse(is_disambiguation(page("mmg_method_vorkath_dhcb.html")))
        self.assertIn(("Money making guide/Killing Vorkath (Dragon hunter crossbow)", "Killing Vorkath (Dragon hunter crossbow)"),
                      disambiguation_targets(html))


class ItemLeadTests(unittest.TestCase):
    """Real lead paragraphs captured 2026-12-04, including the ones the first gear audit got wrong."""

    LEADS = json.loads(page("item_leads_excerpt.json"))

    def reqs(self, name):
        return parse_item_requirements("<div class='mw-parser-output'>" + "".join(self.LEADS[name]) + "</div>")

    def test_must_have_wording(self):
        self.assertEqual(self.reqs("Ahrim's hood"), {"Defence": 70, "Magic": 70})  # was read as Magic 1

    def test_two_skills_joined_by_and(self):
        self.assertEqual(self.reqs("Scythe of vitur"), {"Attack": 80, "Strength": 90})
        self.assertEqual(self.reqs("Zaryte vambraces"), {"Ranged": 80, "Defence": 45})

    def test_level_before_the_word_in(self):
        self.assertEqual(self.reqs("Virtus mask"), {"Magic": 78, "Defence": 75})

    def test_a_single_requirement_is_not_padded(self):
        self.assertEqual(self.reqs("Dragon defender"), {"Defence": 60})

    def test_enchant_requirement_is_not_an_equip_requirement(self):
        self.assertEqual(self.reqs("Amulet of torture"), {"Hitpoints": 75})

    def test_percentage_bonus_is_not_a_level(self):
        self.assertEqual(extract_skill_levels("It provides +1% Magic damage."), {})


class IronmanTests(unittest.TestCase):
    def test_ironman_category_is_excluded(self):
        from tools.parsers.mmg import is_ironman_only

        self.assertTrue(is_ironman_only({"category": "Ironman"}))
        self.assertFalse(is_ironman_only({"category": "Skilling"}))
        self.assertFalse(is_ironman_only({"category": None}))


class HubPageTests(unittest.TestCase):
    def test_method_page_mentioning_the_phrase_is_not_a_hub(self):
        # A real guide was misread as a hub on 2026-12-04 and pulled in every link of the navigation box.
        html = page("mmg_method_vorkath_dhcb.html").replace("</div>", "<p>This guide may refer to disambiguation pages.</p></div>")
        self.assertFalse(is_disambiguation(html))

    def test_only_the_pages_own_list_counts(self):
        html = (
            "<div class='mw-parser-output'><p>Money making guide/X may refer to:</p>"
            "<ul><li><a href='/w/Money_making_guide/A'>A</a></li></ul>"
            "<div class='navbox'><ul><li><a href='/w/Money_making_guide/B'>B</a></li></ul></div></div>"
        )
        self.assertTrue(is_disambiguation(html))
        self.assertEqual(disambiguation_targets(html), [("Money making guide/A", "A")])


class MmgMethodTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detail, cls.warnings = parse_mmg_method(page("mmg_method_vorkath_dhcb.html"), "Vorkath DHCB")

    def test_no_warnings_and_profit(self):
        self.assertEqual(self.warnings, [])
        self.assertEqual(self.detail["profit"], 3558791)

    def test_skills_quests_items_other(self):
        reqs = self.detail["requirements"]
        skills = {(s["skill"], s["level"], s.get("kind")) for s in reqs["skills"]}
        self.assertEqual(skills, {("Ranged", 90, "recommended"), ("Defence", 80, "recommended"), ("Prayer", 74, "recommended")})
        self.assertEqual(reqs["quests"], ["Dragon Slayer II"])
        self.assertEqual(reqs["diaries"], [])
        self.assertEqual(reqs["items"][0], "Dragon hunter crossbow with appropriate ammo (Ruby dragon bolts (e) and Diamond dragon bolts (e))")
        self.assertIn("Food and potions", reqs["items"])
        self.assertIn("Hitpoints recommended", reqs["other"])
        self.assertIn("Various others required for quests", reqs["other"])
        self.assertIn("Construction 82+ for an Ornate rejuvenation pool", reqs["other"])

    def test_assumption_strategy_style_and_xp(self):
        self.assertEqual(self.detail["assumption"], "Assumes 30 kills per hour")
        self.assertEqual(self.detail["strategy_url"], "https://oldschool.runescape.wiki/w/Vorkath/Strategies")
        self.assertEqual(self.detail["style"], "ranged")
        self.assertEqual(self.detail["xp"], [{"skill": "Ranged", "xp_hr": 108000}, {"skill": "Hitpoints", "xp_hr": 36000}])

    def test_page_without_table_warns(self):
        detail, warnings = parse_mmg_method("<p>layout changed</p>", "x")
        self.assertEqual(len(warnings), 1)
        self.assertEqual(detail["requirements"]["skills"], [])

    def test_entry_merges_index_and_method(self):
        rows, _ = parse_mmg_index(page("mmg_index_excerpt.html"))
        row = by_name(rows)["Killing Vorkath (Dragon hunter crossbow)"]
        entry = mmg_entry(row, self.detail, "https://example.test/x")
        self.assertEqual(entry["id"], "killing-vorkath-dragon-hunter-crossbow")
        self.assertEqual((entry["category"], entry["subcategory"], entry["style"]), ("Combat", "High", "ranged"))
        self.assertEqual(entry["gp_hr"], row["gp_hr"])  # the index figure wins
        self.assertEqual(entry["requirements"]["quests"], ["Dragon Slayer II"])
        self.assertEqual(entry["notes"], "Experience per hour: Ranged 108,000, Hitpoints 36,000")
        bare = mmg_entry(by_name(rows)["Opening sinister chests"], None, "u")
        self.assertEqual(bare["requirements"]["skills"][0], {"skill": "Agility", "level": 49})
        self.assertIsNone(bare["style"])


class TrainingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.methods, cls.warnings = parse_training_page(page("training_fishing_excerpt.html"), "Fishing", "https://example.test/Fishing")
        cls.by = by_name(cls.methods)

    def test_headings(self):
        cases = {
            "Levels 88/89/90–99: Redwood trees": (88, 99, "Redwood trees"),
            "Levels 70/80–99: Nightmare Zone": (70, 99, "Nightmare Zone"),
            "Levels 62+: Monkfish": (62, None, "Monkfish"),
            "Levels 20–47/58: Fly fishing": (20, 58, "Fly fishing"),
            "Levels 69-99: Deep sea trawling": (69, 99, "Deep sea trawling"),
        }
        for heading, (lo, hi, name) in cases.items():
            m = LEVELS_RE.match(heading)
            numbers = [int(n) for n in __import__("re").findall(r"\d+", m.group(1))]
            self.assertEqual((numbers[0], max(numbers[1:]) if len(numbers) > 1 else None, m.group(2)), (lo, hi, name), heading)

    def test_method_names(self):
        self.assertEqual(
            sorted(self.by),
            sorted(["Fly fishing (AFK)", "Fly fishing (3-tick)", "Drift net fishing", "Barbarian Fishing (AFK)",
                    "Barbarian Fishing (3-tick)", "Tempoross", "Tempoross (table 2)", "Monkfish", "Dark crabs"]),
        )

    def test_afk_and_tick_columns_are_separate_methods(self):
        afk, tick = self.by["Fly fishing (AFK)"], self.by["Fly fishing (3-tick)"]
        self.assertEqual(afk["xp_hr_by_level"][:3], [[20, 13000], [30, 25000], [40, 30000]])
        self.assertEqual(tick["xp_hr_by_level"][:3], [[20, 23000], [30, 45000], [40, 53000]])
        self.assertGreater(tick["xp_hr"], afk["xp_hr"])
        self.assertEqual((afk["min_level"], afk["max_level"]), (20, 58))
        self.assertEqual(afk["requirements"]["skills"], [{"skill": "Fishing", "level": 20}])

    def test_multi_skill_columns_use_the_pages_skill(self):
        drift = self.by["Drift net fishing"]
        # XP/h has Hunter, Fishing and Total sub-columns; Fishing is the one that belongs to this page.
        self.assertEqual(drift["xp_hr"], 88550)
        self.assertEqual(drift["xp_hr_by_level"][0][0], 47)  # the Fishing level column, not the Hunter one (44)
        self.assertEqual(
            {(s["skill"], s["level"]) for s in drift["requirements"]["skills"]}, {("Fishing", 47), ("Hunter", 44)}
        )
        self.assertEqual(drift["requirements"]["quests"], ["Bone Voyage"])

    def test_gp_column_and_prose_requirements(self):
        monk = self.by["Monkfish"]
        self.assertEqual((monk["min_level"], monk["max_level"]), (62, 99))
        self.assertEqual((monk["xp_hr"], monk["gp_hr"]), (42000, 34300))
        self.assertEqual(monk["requirements"]["quests"], ["Swan Song"])
        self.assertEqual(monk["requirements"]["skills"], [{"skill": "Fishing", "level": 62}])  # the optional 75 Sailing is not required

    def test_prose_only_method(self):
        crabs = self.by["Dark crabs"]
        self.assertEqual(crabs["rate_source"], "prose")
        self.assertEqual(crabs["xp_hr"], 40000)

    def test_ids_are_unique(self):
        ids = [m["id"] for m in self.methods]
        self.assertEqual(len(ids), len(set(ids)))

    def test_other_skills_xp_column_is_dropped(self):
        methods, _ = parse_training_page(page("training_mining_excerpt.html"), "Mining", "u")
        names = [m["name"] for m in methods]
        self.assertEqual(names, ["Iron ore", "Granite"])
        self.assertEqual(by_name(methods)["Granite"]["xp_hr"], 126000)  # not the Smithing column

    def test_icon_only_headers_name_variants(self):
        methods, _ = parse_training_page(page("training_ranged_excerpt.html"), "Ranged", "u")
        self.assertEqual(
            [m["name"] for m in methods],
            ["Chinning maniacal monkeys (Chinchompa)", "Chinning maniacal monkeys (Red chinchompa)", "Chinning maniacal monkeys (Black chinchompa)"],
        )

    def test_prose_requirements_ignore_optional_and_parenthetical_text(self):
        levels, quests = prose_requirements([
            "Karambwan fishing needs 65 Fishing. Good teleports include a Sailor's amulet (requires 67 Sailing). "
            "With 75 Sailing you can also fish at sea. Requires completion of Tai Bwo Wannai Trio to start. "
            "Experience is better after you complete Enakhra's Lament can use the Pharaoh's sceptre."
        ])
        self.assertEqual(levels, {"Fishing": 65})
        self.assertEqual(quests, ["Tai Bwo Wannai Trio"])

    def test_empty_page_warns(self):
        methods, warnings = parse_training_page("<p>none</p>", "Mining", "u")
        self.assertEqual(methods, [])
        self.assertEqual(len(warnings), 1)


class ItemTests(unittest.TestCase):
    def test_equip_requirements_from_real_leads(self):
        self.assertEqual(parse_item_requirements(page("item_masori_body_f_lead.html")), {"Ranged": 80, "Defence": 80})
        self.assertEqual(parse_item_requirements(page("item_dragon_boots_lead.html")), {"Defence": 60})  # "requiring 60 Defence to wear"

    def test_crafting_requirement_is_ignored(self):
        html = "<div class='mw-parser-output'><p>The <b>Thing</b> requires level 90 Crafting to make.</p></div>"
        self.assertIsNone(parse_item_requirements(html))

    def test_wielded_by_players_who_have(self):
        html = ("<div class='mw-parser-output'><p>It can only be wielded by players who have 60 Attack and have "
                "completed the Monkey Madness I quest.</p></div>")  # Dragon scimitar lead, 2026-12-04
        self.assertEqual(parse_item_requirements(html), {"Attack": 60})

    def test_quest_reward_condition_is_not_an_equip_requirement(self):
        html = ("<div class='mw-parser-output'><p>Ava's accumulator is awarded by completing the quest Animal Magnetism "
                "if the player is level 50 Ranged or above.</p></div>")
        self.assertIsNone(parse_item_requirements(html))



class MmgRequirementTextTests(unittest.TestCase):
    """Cells written as prose with inline links (no list) must stay one requirement per line (real pages)."""

    def reqs(self, name):
        detail, _ = parse_mmg_method(page(name), name)
        return detail["requirements"]

    def test_inline_links_do_not_split_a_requirement(self):
        other = self.reqs("mmg_method_thermy_reqs.html")["other"]
        self.assertIn("King's Ransom to use Piety", other)
        self.assertNotIn("to use", other)

    def test_skill_icons_keep_their_skill_name(self):
        other = self.reqs("mmg_method_sinister_chests_reqs.html")["other"]
        self.assertEqual(len(other), 1)
        self.assertIn("Construction 50 and Magic 40 for Teleport to House", other[0])
        self.assertTrue(other[0].startswith("Hard Ardougne Diary recommended"))

    def test_quest_cell_ignores_links_inside_qualifiers(self):
        reqs = self.reqs("mmg_method_steam_runes_reqs.html")
        self.assertEqual(reqs["quests"], ["Lunar diplomacy", "Enter the Abyss"])
        self.assertIn("Graceful outfit (for better run restoration), Raiments of the Eye (for more runes per trip)", reqs["other"])

    def test_quest_list_on_one_line(self):
        from tools.parsers.mmg import quest_names
        cell = BeautifulSoup('<td><a href="/w/A">Dragon Slayer II</a>, <a href="/w/B">Monkey Madness I</a> and '
                             '<a href="/w/C">Sins of the Father</a></td>', "html.parser").td
        self.assertEqual(quest_names(cell), ["Dragon Slayer II", "Monkey Madness I", "Sins of the Father"])

    def test_no_fragments_anywhere(self):
        for name in ("mmg_method_thermy_reqs.html", "mmg_method_sinister_chests_reqs.html",
                     "mmg_method_steam_runes_reqs.html", "mmg_method_vorkath_dhcb.html"):
            reqs = self.reqs(name)
            for line in reqs["items"] + reqs["other"]:
                self.assertFalse(line[0].islower() and len(line.split()) < 3, f"{name}: fragment {line!r}")


class SummaryTableTests(unittest.TestCase):
    def test_slayer_task_summary_rows_become_methods(self):
        methods, warnings = parse_training_page(page("slayer_task_summary_excerpt.html"), "Slayer", "https://w/Slayer_training")
        self.assertEqual(warnings, [])
        by = by_name(methods)
        self.assertEqual(by["Aberrant spectres"]["min_level"], 60)
        self.assertEqual(by["Aberrant spectres"]["xp_hr"], 35000)
        self.assertEqual(by["Aberrant spectres"]["requirements"]["skills"], [{"skill": "Slayer", "level": 60}])
        self.assertEqual(by["Abyssal demons (Magic)"]["xp_hr"], 80000)
        self.assertEqual(by["Abyssal demons (Venator Bow)"]["xp_hr"], 53000)
        self.assertEqual(by["Abyssal demons (Melee)"]["xp_hr"], 40000)
        self.assertEqual(by["Ankou"]["requirements"]["skills"], [])
        self.assertTrue(by["Abyssal demons (Magic)"]["url"].endswith("#Task_summary"))
        self.assertIn("block for XP", by["Abyssal demons (Magic)"]["notes"])
        self.assertTrue(all(m["rate_source"] == "summary" for m in methods))

    def test_woodcutting_level_99_table_and_table_captions(self):
        methods, _ = parse_training_page(page("training_woodcutting_excerpt.html"), "Woodcutting", "https://w/WC")
        by = by_name(methods)
        self.assertEqual(by["Teak trees (1.5-tick woodcutting)"]["xp_hr"], 235000)
        self.assertEqual(by["Teak trees (2-tick woodcutting)"]["xp_hr"], 215000)
        self.assertNotIn("Teak logs", by)  # covered by the Teak trees section
        oak = by["Oak logs"]
        self.assertEqual((oak["min_level"], oak["xp_hr"], oak["rate_basis"], oak["members"]), (15, 40000, "at level 99", False))
        self.assertEqual(by["Normal logs"]["xp_hr"], 18750)  # upper end of '12,500–18,750'
        self.assertTrue(by["Achey logs"]["members"])

    def test_described_rows_get_short_names_and_skip_known_methods(self):
        # Layout of the Magic training page's level table as fetched on 2026-12-14 (the 2026-12-04 capture predates it).
        html = """<div class="mw-parser-output">
<h3 id="Levels_55-99:_High_Level_Alchemy">Levels 55-99: High Level Alchemy</h3>
<p>Players gain around 78,000 experience per hour casting High Level Alchemy.</p>
<h2 id="Levels">Experience by level</h2>
<table class="wikitable"><tr><th>Level</th><th>Method and infos</th><th>XP/h</th></tr>
<tr><td>7</td><td>Using Lvl-1 Enchant to enchant Sapphire jewellery. Assuming you have all the materials, you can
enchant approximately 1,600 items an hour.</td><td>28,000</td></tr>
<tr><td>55</td><td>Casting High Level Alchemy. You can cast High level alchemy up to 1,200 times an hour.</td><td>78,000</td></tr>
<tr><td>71</td><td>Hunter Kit can bring a decent profit as long as a staff of earth is used. (Note: Requires Dream Mentor.)</td><td>52,000</td></tr>
<tr><td>86</td><td>Cast Plank Make. Use a staff of earth for the lowest rune cost.</td><td>166,000</td></tr>
</table></div>"""
        methods, _ = parse_training_page(html, "Magic", "https://w/Magic")
        names = [m["name"] for m in methods]
        self.assertEqual(names, ["High Level Alchemy", "Using Lvl-1 Enchant to enchant Sapphire jewellery",
                                 "Hunter Kit can bring a decent profit", "Cast Plank Make"])
        plank = by_name(methods)["Cast Plank Make"]
        self.assertEqual((plank["min_level"], plank["xp_hr"]), (86, 166000))
        self.assertIn("staff of earth", plank["notes"])

    def test_rate_variants(self):
        from tools.parsers.training import rate_variants
        self.assertEqual(rate_variants("80,000 (Magic) 53,000 (Venator Bow) 40,000 (Melee)"),
                         [(80000, "Magic"), (53000, "Venator Bow"), (40000, "Melee")])
        self.assertEqual(rate_variants("12,500–18,750"), [(18750, "")])
        self.assertEqual(rate_variants("35k"), [(35000, "")])
        self.assertEqual(rate_variants("Varies"), [])


class ProseRateTests(unittest.TestCase):
    def test_worked_examples_are_not_rates(self):
        from tools.parsers.training import prose_rates
        text = ("For example, if it took the player 5 minutes to do a tree run and the player gained 100,000 Farming "
                "experience from the run, the experience rate would effectively be 1,200,000 experience per hour. "
                "Players can get around 90,000 experience per hour at level 74.")
        self.assertEqual(prose_rates([text]), [(90000, 74)])
if __name__ == "__main__":
    unittest.main()
