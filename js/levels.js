// Skill names, XP table and combat level maths. Pure functions, no DOM.

export const SKILLS = [
  "Attack", "Defence", "Strength", "Hitpoints", "Ranged", "Prayer", "Magic",
  "Cooking", "Woodcutting", "Fletching", "Fishing", "Firemaking", "Crafting",
  "Smithing", "Mining", "Herblore", "Agility", "Thieving", "Slayer", "Farming",
  "Runecraft", "Hunter", "Construction", "Sailing",
];

// Order of the in-game skills tab (three columns, read row by row).
export const SKILL_PANEL_ORDER = [
  "Attack", "Hitpoints", "Mining",
  "Strength", "Agility", "Smithing",
  "Defence", "Herblore", "Fishing",
  "Ranged", "Thieving", "Cooking",
  "Prayer", "Crafting", "Firemaking",
  "Magic", "Fletching", "Woodcutting",
  "Runecraft", "Slayer", "Farming",
  "Construction", "Hunter", "Sailing",
];

const ALIASES = {
  runecrafting: "Runecraft",
  defense: "Defence",
  hitpoint: "Hitpoints",
  hp: "Hitpoints",
  range: "Ranged",
  ranging: "Ranged",
  "woodcutting": "Woodcutting",
};

const BY_LOWER = new Map(SKILLS.map((s) => [s.toLowerCase(), s]));

/** Returns the canonical skill name for any spelling the wiki or hiscores uses, or null. */
export function normalizeSkillName(name) {
  const key = String(name ?? "").trim().toLowerCase();
  if (!key) return null;
  return BY_LOWER.get(key) ?? ALIASES[key] ?? null;
}

export const MAX_LEVEL = 99;
const VIRTUAL_CAP = 126;

// xp(L) = floor(1/4 * sum_{l=1}^{L-1} floor(l + 300 * 2^(l/7)))
const XP_TABLE = (() => {
  const table = [0, 0];
  let points = 0;
  for (let l = 1; l < VIRTUAL_CAP; l += 1) {
    points += Math.floor(l + 300 * Math.pow(2, l / 7));
    table[l + 1] = Math.floor(points / 4);
  }
  return table;
})();

export function xpForLevel(level) {
  const l = Math.max(1, Math.min(VIRTUAL_CAP, Math.floor(level)));
  return XP_TABLE[l];
}

export function levelForXp(xp, { virtual = false } = {}) {
  const cap = virtual ? VIRTUAL_CAP : MAX_LEVEL;
  let level = 1;
  while (level < cap && xp >= XP_TABLE[level + 1]) level += 1;
  return level;
}

export function xpToNextLevel(xp) {
  const level = levelForXp(xp);
  if (level >= MAX_LEVEL) return 0;
  return XP_TABLE[level + 1] - xp;
}

/** Combat level from a { Skill: level } map (missing skills count as level 1, Hitpoints 10). */
export function combatLevel(levels) {
  const get = (s, d = 1) => Number(levels?.[s] ?? d);
  const base = 0.25 * (get("Defence") + get("Hitpoints", 10) + Math.floor(get("Prayer") / 2));
  const melee = 0.325 * (get("Attack") + get("Strength"));
  const ranged = 0.325 * Math.floor(get("Ranged") * 1.5);
  const magic = 0.325 * Math.floor(get("Magic") * 1.5);
  return Math.floor(base + Math.max(melee, ranged, magic));
}
