import test from "node:test";
import assert from "node:assert/strict";
import { xpForLevel, levelForXp, xpToNextLevel, combatLevel, normalizeSkillName, SKILLS, SKILL_PANEL_ORDER } from "../js/levels.js";

test("XP table matches known thresholds", () => {
  assert.equal(xpForLevel(1), 0);
  assert.equal(xpForLevel(2), 83);
  assert.equal(xpForLevel(10), 1154);
  assert.equal(xpForLevel(50), 101333);
  assert.equal(xpForLevel(70), 737627);
  assert.equal(xpForLevel(92), 6517253);
  assert.equal(xpForLevel(99), 13034431);
});

test("levelForXp boundaries and cap", () => {
  assert.equal(levelForXp(0), 1);
  assert.equal(levelForXp(82), 1);
  assert.equal(levelForXp(83), 2);
  assert.equal(levelForXp(13034430), 98);
  assert.equal(levelForXp(13034431), 99);
  assert.equal(levelForXp(200_000_000), 99);
  assert.equal(levelForXp(200_000_000, { virtual: true }), 126);
});

test("xpToNextLevel", () => {
  assert.equal(xpToNextLevel(0), 83);
  assert.equal(xpToNextLevel(13034431), 0);
});

test("combat level", () => {
  const maxed = Object.fromEntries(SKILLS.map((s) => [s, 99]));
  assert.equal(combatLevel(maxed), 126);
  assert.equal(combatLevel({}), 3);
  assert.equal(combatLevel({ Attack: 1, Strength: 1, Defence: 1, Hitpoints: 10 }), 3);
});

test("skill name normalisation", () => {
  assert.equal(normalizeSkillName("defence"), "Defence");
  assert.equal(normalizeSkillName("Runecrafting"), "Runecraft");
  assert.equal(normalizeSkillName("Range"), "Ranged");
  assert.equal(normalizeSkillName("Not a skill"), null);
});

test("panel order covers every skill once", () => {
  assert.equal(SKILL_PANEL_ORDER.length, SKILLS.length);
  assert.deepEqual([...SKILL_PANEL_ORDER].sort(), [...SKILLS].sort());
});
