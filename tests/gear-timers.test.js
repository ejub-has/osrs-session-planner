import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { evaluateStyle, filterStyle, itemUrl, reqLabel, GEAR_STYLES } from "../js/gear.js";
import { TimerStore, cropMinutes, cropOptions, formatDuration, formatMinutes, isReady, readyAt, remainingMs } from "../js/timers.js";
import { memoryStorage } from "../js/store.js";
import { toCsv, csvCell } from "../js/exporter.js";

const gear = JSON.parse(readFileSync(new URL("../data/gear.json", import.meta.url), "utf8"));
const patches = JSON.parse(readFileSync(new URL("../data/patches.json", import.meta.url), "utf8"));

const account = (levels) => ({
  skills: new Proxy({}, { get: (_, k) => ({ level: levels[k] ?? 1 }) }),
});

test("gear data covers all three styles with requirement entries", () => {
  for (const style of GEAR_STYLES) {
    const slots = Object.keys(gear.styles[style].slots);
    assert.ok(slots.includes("weapon") && slots.includes("body"), style);
  }
});

test("best usable item is the first one the account can wear", () => {
  const slots = evaluateStyle(gear, "ranged", account({ Ranged: 75, Defence: 75 }));
  const head = slots.find((s) => s.slot === "head");
  assert.equal(head.items[head.bestIndex].name, "Armadyl helmet");
  assert.equal(head.items[0].state, "locked");
  assert.equal(head.items[0].missing.length, 2);
});

test("without an account every item is unknown and nothing is best", () => {
  const slots = evaluateStyle(gear, "melee", null);
  assert.ok(slots.every((s) => s.bestIndex === -1));
  assert.ok(slots.every((s) => s.items.every((i) => i.state === "unknown")));
});

test("usableOnly dims locked items; hide mode removes them; search narrows", () => {
  const slots = evaluateStyle(gear, "magic", account({ Magic: 70, Defence: 70 }));
  const dimmed = filterStyle(slots, { usableOnly: true, mode: "dim" });
  assert.ok(dimmed.flatMap((s) => s.items).some((i) => i.dim));
  const hidden = filterStyle(slots, { usableOnly: true, mode: "hide" });
  assert.ok(hidden.flatMap((s) => s.items).every((i) => !i.dim && i.state === "usable"));
  const searched = filterStyle(slots, { query: "ahrim" });
  assert.ok(searched.flatMap((s) => s.items).every((i) => /ahrim/i.test(i.name)));
});

test("item urls and requirement labels", () => {
  assert.equal(itemUrl("https://w.test/w/", "Masori mask (f)"), "https://w.test/w/Masori_mask_(f)");
  assert.equal(itemUrl("https://w.test/w/", "Osmumten's fang"), "https://w.test/w/Osmumten's_fang");
  assert.equal(reqLabel([{ skill: "Ranged", level: 80 }, { skill: "Defence", level: 80 }]), "Ranged 80, Defence 80");
  assert.equal(reqLabel([]), "No skill requirement");
});

test("patch data matches the wiki growth table", () => {
  const herb = patches.patches.find((p) => p.id === "herb").crops[0];
  assert.equal(cropMinutes(herb), 80);
  const tree = patches.patches.find((p) => p.id === "tree").crops.find((c) => c.name === "Magic");
  assert.equal(cropMinutes(tree), 480);
  const fruit = patches.patches.find((p) => p.id === "fruit-tree").crops[0];
  assert.equal(cropMinutes(fruit), 960);
  assert.equal(patches.birdhouse.minutes, 50);
  assert.ok(cropOptions(patches).length > 20);
});

test("timer maths and formatting", () => {
  const t = { startedAt: 1_000_000, minutes: 80 };
  assert.equal(readyAt(t), 1_000_000 + 4_800_000);
  assert.equal(remainingMs(t, 1_000_000), 4_800_000);
  assert.equal(remainingMs(t, 9_000_000), 0);
  assert.equal(isReady(t, readyAt(t)), true);
  assert.equal(formatDuration(4_800_000), "1:20:00");
  assert.equal(formatDuration(59_000), "0:59");
  assert.equal(formatMinutes(80), "1 h 20 min");
  assert.equal(formatMinutes(50), "50 min");
});

test("TimerStore persists, sorts by ready time and ignores corrupt entries", () => {
  const storage = memoryStorage();
  let now = 1_000;
  let n = 0;
  const store = new TimerStore(storage, { now: () => now, idFn: () => `id${(n += 1)}` });
  store.add({ kind: "farm", label: "Herb", minutes: 80 });
  store.add({ kind: "birdhouse", label: "Birdhouses", minutes: 50 });
  assert.deepEqual(store.list().map((t) => t.label), ["Birdhouses", "Herb"]);
  const reloaded = new TimerStore(storage, { now: () => now });
  assert.equal(reloaded.list().length, 2);
  storage.setItem("osrs.timers.v1", JSON.stringify([{ id: "x" }, null, "junk"]));
  assert.equal(new TimerStore(storage).list().length, 0);
  store.remove("id1");
  assert.equal(store.list().length, 1);
  now = 1_000 + 51 * 60_000;
  store.clearReady();
  assert.equal(store.list().length, 0);
});

test("CSV export escapes quotes and neutralises formulas", () => {
  assert.equal(csvCell('a "b", c'), '"a ""b"", c"');
  assert.equal(csvCell("=SUM(A1)"), "'=SUM(A1)");
  assert.equal(csvCell(null), "");
  const csv = toCsv([{ label: "Name", value: (r) => r.n }, { label: "Rate", value: (r) => r.r }], [{ n: "A", r: 1 }]);
  assert.equal(csv, "Name,Rate\r\nA,1\r\n");
});

test("loadout picks the best usable item and the cheapest upgrade above it", async () => {
  const { loadout, evaluateStyle } = await import("../js/gear.js");
  const gear = { styles: { melee: { slots: { weapon: [
    { name: "Top", reqs: [{ skill: "Attack", level: 90 }] },
    { name: "Close", reqs: [{ skill: "Attack", level: 82 }] },
    { name: "Far", reqs: [{ skill: "Attack", level: 85 }] },
    { name: "Have", reqs: [{ skill: "Attack", level: 75 }] },
    { name: "Old", reqs: [] },
  ], body: [{ name: "Free", reqs: [] }] } } } };
  const account = { skills: { Attack: { level: 80 } } };
  const [weapon, body] = loadout(evaluateStyle(gear, "melee", account));
  assert.equal(weapon.top.name, "Top");
  assert.equal(weapon.best.name, "Have");
  assert.equal(weapon.next.name, "Close");
  assert.equal(weapon.nextGap, 2);
  assert.equal(weapon.isBis, false);
  assert.equal(body.best.name, "Free");
  assert.equal(body.next, null);
  assert.equal(body.isBis, true);
  const [anon] = loadout(evaluateStyle(gear, "melee", null));
  assert.equal(anon.best, null);
  assert.equal(anon.top.name, "Top");
});
