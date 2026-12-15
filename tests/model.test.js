import test from "node:test";
import assert from "node:assert/strict";
import { evaluateRequirements, deficitLabel } from "../js/requirements.js";
import { buildRows, classifyEntry, effectiveRate, primarySkill, DEFAULT_FILTERS, matchesQuery } from "../js/model.js";

const account = (levels) => ({
  rsn: "Test",
  skills: new Proxy({}, { get: (_, k) => ({ level: levels[k] ?? 1, xp: 0, rank: -1 }) }),
});

const xp = (over = {}) => ({
  id: "x", type: "xp", skill: "Fishing", name: "Monkfish", min_level: 62, max_level: null,
  xp_hr: 35800, gp_hr: 28310,
  requirements: { skills: [{ skill: "Fishing", level: 62 }], quests: ["Swan Song"], diaries: [], items: [], other: [] },
  ...over,
});

const gp = (over = {}) => ({
  id: "g", type: "gp", name: "Killing Vorkath", gp_hr: 3500000, category: "Combat",
  requirements: {
    skills: [{ skill: "Ranged", level: 90, kind: "recommended" }, { skill: "Defence", level: 80, kind: "recommended" }],
    quests: ["Dragon Slayer II"], diaries: [], items: [], other: [],
  },
  ...over,
});

test("evaluateRequirements: skills decide qualification, quests are notes", () => {
  const ok = evaluateRequirements(xp().requirements, account({ Fishing: 70 }), {});
  assert.equal(ok.qualified, true);
  assert.equal(ok.quests[0].status, "unknown");
  const no = evaluateRequirements(xp().requirements, account({ Fishing: 60 }), {});
  assert.equal(no.qualified, false);
  assert.equal(no.maxDeficit, 2);
  assert.equal(deficitLabel(no.unmet), "Needs Fishing 62 (you 60)");
});

test("evaluateRequirements: quest marks and no account", () => {
  const marked = evaluateRequirements(xp().requirements, account({ Fishing: 70 }), { "Swan Song": true });
  assert.equal(marked.quests[0].status, "done");
  const anon = evaluateRequirements(xp().requirements, null, {});
  assert.equal(anon.qualified, null);
  assert.equal(anon.skills[0].ok, null);
});

test("recommended skills never lock a method", () => {
  const ev = evaluateRequirements(gp().requirements, account({ Ranged: 70, Defence: 60 }), {});
  assert.equal(ev.qualified, true);
  assert.equal(ev.skills[0].ok, false);
});

test("effectiveRate uses the row at the account's level", () => {
  const e = xp({ xp_hr: 53000, xp_hr_by_level: [[20, 23000], [30, 45000], [40, 53000]] });
  assert.equal(effectiveRate(e, account({ Fishing: 35 })), 45000);
  assert.equal(effectiveRate(e, account({ Fishing: 50 })), 53000);
  assert.equal(effectiveRate(e, account({ Fishing: 10 })), 23000);
  assert.equal(effectiveRate(e, null), 53000);
  assert.equal(effectiveRate(gp(), null), 3500000);
});

test("primarySkill picks the highest required level, falling back to recommended", () => {
  assert.deepEqual(primarySkill(xp()), { skill: "Fishing", level: 62 });
  assert.equal(primarySkill(gp()).skill, "Ranged");
});

test("classification: locked entries dim only when qualifiedOnly is on", () => {
  const a = account({ Fishing: 50 });
  const on = classifyEntry(xp(), { account: a, filters: { ...DEFAULT_FILTERS } });
  assert.equal(on.status, "locked");
  assert.equal(on.dim, true);
  assert.equal(on.reasons[0].code, "locked");
  const off = classifyEntry(xp(), { account: a, filters: { ...DEFAULT_FILTERS, qualifiedOnly: false } });
  assert.equal(off.dim, false);
  assert.equal(off.status, "locked");
});

test("window filter flags methods more than N levels below you", () => {
  const filters = { ...DEFAULT_FILTERS, windowOn: true, windowLevels: 10 };
  const near = classifyEntry(xp(), { account: account({ Fishing: 70 }), filters });
  assert.equal(near.dim, false);
  const far = classifyEntry(xp(), { account: account({ Fishing: 90 }), filters });
  assert.equal(far.dim, true);
  assert.match(far.reasons[0].label, /28 levels below/);
});

test("methods whose range ended are marked past", () => {
  const e = xp({ min_level: 20, max_level: 47, requirements: { skills: [{ skill: "Fishing", level: 20 }] } });
  const c = classifyEntry(e, { account: account({ Fishing: 60 }), filters: { ...DEFAULT_FILTERS, windowOn: true } });
  assert.equal(c.status, "past");
  assert.equal(c.dim, true);
});

test("min rate, skill and category filters", () => {
  const a = account({ Fishing: 99 });
  assert.equal(classifyEntry(xp(), { account: a, filters: { ...DEFAULT_FILTERS, minRate: 40000 } }).dim, true);
  assert.equal(classifyEntry(xp(), { account: a, filters: { ...DEFAULT_FILTERS, skill: "Mining" } }).dim, true);
  assert.equal(classifyEntry(gp(), { account: a, filters: { ...DEFAULT_FILTERS, category: "Skilling" } }).dim, true);
});

test("buildRows: search hides, filters dim, dimmed rows sort last, hide mode removes them", () => {
  const entries = [
    xp({ name: "Locked high", min_level: 90, xp_hr: 90000, requirements: { skills: [{ skill: "Fishing", level: 90 }] } }),
    xp({ name: "Open low", min_level: 20, xp_hr: 20000, requirements: { skills: [{ skill: "Fishing", level: 20 }] } }),
    xp({ name: "Open mid", min_level: 40, xp_hr: 30000, requirements: { skills: [{ skill: "Fishing", level: 40 }] } }),
  ];
  const ctx = { account: account({ Fishing: 50 }), filters: { ...DEFAULT_FILTERS }, query: "", mode: "dim" };
  const rows = buildRows(entries, ctx);
  assert.deepEqual(rows.map((r) => r.entry.name), ["Open mid", "Open low", "Locked high"]);
  assert.deepEqual(rows.map((r) => r.dim), [false, false, true]);
  assert.equal(buildRows(entries, { ...ctx, mode: "hide" }).length, 2);
  assert.deepEqual(buildRows(entries, { ...ctx, query: "locked" }).map((r) => r.entry.name), ["Locked high"]);
});

test("search covers requirement text", () => {
  assert.equal(matchesQuery(gp(), "dragon slayer"), true);
  assert.equal(matchesQuery(gp(), "ranged 90"), true);
  assert.equal(matchesQuery(gp(), "zulrah"), false);
});

test("skill notes from the wiki are carried through and recommended skills never gate", () => {
  const ev = evaluateRequirements(
    { skills: [{ skill: "Magic", level: 82, kind: "recommended", note: "for Magic Imbue" }, { skill: "Runecraft", level: 19 }] },
    account({ Runecraft: 25, Magic: 50 }),
  );
  assert.equal(ev.skills[0].note, "for Magic Imbue");
  assert.equal(ev.skills[1].note, "");
  assert.equal(ev.qualified, true);
});

test("search matches the wiki subcategory", () => {
  const entry = { id: "g", type: "gp", name: "Killing something", category: "Combat", subcategory: "Mid", gp_hr: 1, requirements: {} };
  assert.equal(matchesQuery(entry, "combat mid"), true);
  assert.equal(matchesQuery(entry, "herblore"), false);
});

test("hoursToLevel uses the account's XP and the method rate", async () => {
  const { hoursToLevel, formatHours } = await import("../js/model.js");
  const { xpForLevel } = await import("../js/levels.js");
  const account = { skills: { Fishing: { level: 70, xp: xpForLevel(70) } } };
  const entry = { type: "xp", skill: "Fishing" };
  const toNext = xpForLevel(71) - xpForLevel(70);
  assert.equal(hoursToLevel(entry, account, toNext), 1);
  assert.equal(hoursToLevel(entry, account, toNext * 2, 71), 0.5);
  assert.equal(hoursToLevel(entry, account, 50000, 60), 0);
  assert.ok(Math.abs(hoursToLevel(entry, account, 100000, 99) - (13034431 - xpForLevel(70)) / 100000) < 1e-9);
  assert.equal(hoursToLevel(entry, null, 1000), null);
  assert.equal(hoursToLevel({ type: "gp" }, account, 1000), null);
  assert.equal(hoursToLevel(entry, account, 0), null);
  assert.deepEqual([0.25, 3.21, 41.4, 0, null].map(formatHours), ["15 min", "3.2 h", "41 h", "done", "—"]);
});

test("buildRows sorts by the chosen column, keeps dimmed rows last and nulls last", async () => {
  const { buildRows } = await import("../js/model.js");
  const gp = (id, gp_hr, cat, intensity) => ({ id, type: "gp", name: id, gp_hr, category: cat, intensity, requirements: { skills: [] } });
  const entries = [gp("a", 1_000_000, "Skilling", "High"), gp("b", 3_000_000, "Combat", "Low"), gp("c", null, "Collecting", null), gp("d", 2_000_000, "Combat", "Moderate")];
  const ctx = (sort) => ({ account: null, filters: { ...DEFAULT_FILTERS, qualifiedOnly: false }, query: "", mode: "dim", sort });
  const ids = (sort) => buildRows(entries, ctx(sort)).map((r) => r.entry.id);
  assert.deepEqual(ids(undefined), ["b", "d", "a", "c"]);
  assert.deepEqual(ids({ key: "rate", dir: "asc" }), ["a", "d", "b", "c"]);
  assert.deepEqual(ids({ key: "name", dir: "asc" }), ["a", "b", "c", "d"]);
  assert.deepEqual(ids({ key: "intensity", dir: "asc" }), ["b", "d", "a", "c"]);
  assert.deepEqual(ids({ key: "category", dir: "asc" }), ["c", "b", "d", "a"]);  // Combat ties by rate
  const xpRows = buildRows([
    { id: "x1", type: "xp", skill: "Fishing", name: "x1", min_level: 1, xp_hr: 50000, gp_hr: 10, requirements: {} },
    { id: "x2", type: "xp", skill: "Fishing", name: "x2", min_level: 1, xp_hr: 40000, gp_hr: 900000, requirements: {} },
    { id: "x3", type: "xp", skill: "Fishing", name: "x3", min_level: 1, xp_hr: 60000, requirements: {} },
  ], ctx({ key: "gp", dir: "desc" }));
  assert.deepEqual(xpRows.map((r) => r.entry.id), ["x2", "x1", "x3"]);
});
