"""Synthetic HTML shaped like the wiki pages inspected on 2026-12-03.

Real pages are captured by the probe workflow (tools/probe.py); these fixtures keep the unit tests
independent of the network.
"""

MMG_INDEX = """
<div class="mw-parser-output">
<table class="wikitable sortable">
<tr><th>Method</th><th>Hourly profit</th><th>Skill requirements</th><th>Category</th><th>Intensity</th><th>Members</th></tr>
<tr><td><a href="/w/Money_making_guide/Killing_Vorkath">Killing Vorkath</a></td><td>3,561,172</td>
    <td><span data-skill="Ranged" data-level="90">Ranged 90</span></td><td>Combat</td><td>High</td><td>Yes</td></tr>
<tr><td><a href="/w/Money_making_guide/Picking_flax">Picking flax</a></td><td>120,500</td>
    <td>None</td><td>Collecting</td><td>Low</td><td>No</td></tr>
<tr><td>Footer row without a link</td><td>1</td><td></td><td></td><td></td><td></td></tr>
</table></div>
"""

MMG_METHOD = """
<div class="mw-parser-output">
<p>This method assumes 30 kills per hour; up to 33 is possible with maxed stats.</p>
<div class="mw-heading mw-heading2"><h2 id="Requirements">Requirements</h2></div>
<div class="mw-heading mw-heading3"><h3 id="Skills">Skills</h3></div>
<ul><li>Ranged 90+ and Hitpoints are recommended.</li><li>Defence 80+ and Prayer 74+ (for Rigour) are also recommended.</li>
<li>Various others required for quests</li></ul>
<div class="mw-heading mw-heading3"><h3 id="Items">Items</h3></div>
<ul><li>Dragon hunter crossbow</li><li>Salve amulet</li></ul>
<div class="mw-heading mw-heading3"><h3 id="Quest">Quest</h3></div>
<ul><li>Completion of <a href="/w/Dragon_Slayer_II">Dragon Slayer II</a></li></ul>
<div class="mw-heading mw-heading3"><h3 id="Other">Other</h3></div>
<ul><li>Construction 82+ for an Ornate rejuvenation pool</li></ul>
<div class="mw-heading mw-heading2"><h2 id="Results">Results</h2></div>
<div class="mw-heading mw-heading3"><h3 id="Profit">Profit</h3></div>
<p>Profit: 3,561,172</p>
<div class="mw-heading mw-heading3"><h3 id="Experience_gained">Experience gained</h3></div>
<ul><li>Ranged: 100,000</li><li>Hitpoints: 33,000</li></ul>
<p>For overall boss strategy, please see the <a href="/w/Vorkath/Strategies">strategy page</a>.</p>
</div>
"""

MMG_DISAMBIG = """
<div class="mw-parser-output"><p>Money making guide/Killing Vorkath may refer to:</p>
<ul><li><a href="/w/Money_making_guide/Killing_Vorkath_(Toxic_blowpipe)">Killing Vorkath (Toxic blowpipe)</a></li>
<li><a href="/w/Money_making_guide/Killing_Vorkath_(Dragon_hunter_crossbow)">Killing Vorkath (Dragon hunter crossbow)</a></li></ul>
<div id="disambig">This page is used to distinguish between articles with similar names. Category: Disambiguation</div></div>
"""

TRAINING = """
<div class="mw-parser-output">
<div class="mw-heading mw-heading3"><h3 id="Levels_20.E2.80.9347.2F58:_Fly_fishing">Levels 20–47/58: Fly fishing</h3></div>
<p>Requires 20 Fishing, a fly fishing rod and feathers. Fishing at the Barbarian Village.</p>
<table class="wikitable"><tr><th>Fishing level</th><th>XP/h (AFK)</th><th>XP/h (3-tick)</th></tr>
<tr><td>20</td><td>13,000</td><td>23,000</td></tr><tr><td>30</td><td>25,000</td><td>45,000</td></tr><tr><td>40</td><td>30,000</td><td>53,000</td></tr></table>
<div class="mw-heading mw-heading3"><h3 id="Levels_62.2B:_Monkfish">Levels 62+: Monkfish</h3></div>
<p>Requires 62 Fishing and completing Swan Song.</p>
<table class="wikitable"><tr><th>Level</th><th>XP/h</th><th>GP/h</th></tr><tr><td>62</td><td>35,800</td><td>28,310</td></tr></table>
<div class="mw-heading mw-heading3"><h3 id="Leechfin">Levels 78–99: Leechfin</h3></div>
<p>Requires 78 Fishing, completing The Blood Moon Rises, and a big fishing net.</p>
<table class="wikitable"><tr><th>Level</th><th>XP/hr</th></tr><tr><td>78</td><td>Unknown</td></tr></table>
</div>
"""

ITEM_LEAD = """
<div class="mw-parser-output"><p>The <b>Masori body (f)</b> is a fortified body that requires level 80 <a>Ranged</a> and <a>Defence</a> to equip.
It also needs 90 Crafting to make.</p></div>
"""

ITEM_CRAFT_ONLY = """
<div class="mw-parser-output"><p>The <b>Thing</b> requires level 90 Crafting to make.</p></div>
"""
