"""Equipment requirement parsing from an item page's lead section."""
from __future__ import annotations

import re

from .common import extract_skill_levels, soup_of, text_of

_WEAR = re.compile(r"\b(equip|equipped|wield|wielded|wear|worn)\b", re.I)
# "requirements" (as in "higher level requirements to wear") does not state a level, so it is not matched.
_NEED = re.compile(r"\b(requires?|requiring|required|must have|needs?|who have|with at least)\b", re.I)


def parse_item_requirements(html: str) -> dict[str, int] | None:
    """Skill levels needed to wear or wield the item, or None when the lead states none.

    Only sentences about equipping count, so 'requires 90 Crafting to make' is ignored.
    """
    soup = soup_of(html)
    root = soup.select_one("div.mw-parser-output") or soup
    for p in root.find_all("p", limit=6):
        for sentence in re.split(r"(?<=[.!?])\s+", text_of(p)):
            if _WEAR.search(sentence) and _NEED.search(sentence):
                levels = extract_skill_levels(sentence)
                if levels:
                    return levels
    return None
