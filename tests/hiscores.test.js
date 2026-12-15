import test from "node:test";
import assert from "node:assert/strict";
import { normalizeRsn, parseHiscores, fetchHiscores, LookupError, proxyRequestUrl } from "../js/hiscores.js";
import { SKILLS } from "../js/levels.js";

const jsonPayload = {
  skills: [
    { id: 0, name: "Overall", rank: 1000, level: 2100, xp: 150000000 },
    { id: 1, name: "Attack", rank: 5, level: 99, xp: 13034431 },
    { id: 4, name: "Hitpoints", rank: 5, level: 99, xp: 14000000 },
    { id: 12, name: "Runecrafting", rank: -1, level: 1, xp: 0 },
    { id: 11, name: "Fishing", rank: 10, level: 70, xp: 737627 },
    { id: 99, name: "Mystery", rank: 1, level: 5, xp: 5 },
  ],
  activities: [],
};

test("normalizeRsn accepts and cleans valid names", () => {
  assert.deepEqual(normalizeRsn("  Iron_Man  1 "), { ok: true, rsn: "Iron Man 1" });
  assert.equal(normalizeRsn("").ok, false);
  assert.equal(normalizeRsn("thirteen chars").ok, false);
  assert.equal(normalizeRsn("bad!name").ok, false);
});

test("parseHiscores reads the JSON form and fills gaps", () => {
  const a = parseHiscores(jsonPayload, "Test");
  assert.equal(a.skills.Attack.level, 99);
  assert.equal(a.skills.Runecraft.level, 1);
  assert.equal(a.skills.Fishing.xp, 737627);
  assert.equal(a.overall.level, 2100);
  assert.ok(a.missingSkills.includes("Sailing"));
  assert.equal(a.skills.Defence.level, 1);
  assert.equal(a.skills.Hitpoints.level, 99);
});

test("parseHiscores reads the CSV form and clamps unranked rows", () => {
  const rows = ["-1,-1,-1"];
  rows[0] = "50,1500,60000000";
  for (let i = 0; i < SKILLS.length; i += 1) rows.push(i === 1 ? "-1,-1,-1" : "-1,1,0");
  rows.push("-1,-1"); // activity rows are ignored
  const a = parseHiscores(rows.join("\n"));
  assert.equal(a.overall.level, 1500);
  assert.equal(a.skills.Attack.level, 1);
  assert.equal(a.skills.Defence.level, 1);
  assert.equal(a.skills.Hitpoints.level, 10);
});

test("parseHiscores rejects HTML and empty payloads", () => {
  assert.throws(() => parseHiscores("<html></html>"), LookupError);
  assert.throws(() => parseHiscores({}), LookupError);
});

const respond = (status, body) => async () => ({ status, ok: status >= 200 && status < 300, text: async () => body });

test("fetchHiscores returns a parsed account", async () => {
  const a = await fetchHiscores("Test", {
    fetchImpl: respond(200, JSON.stringify(jsonPayload)),
    directBase: "https://example.test/hs",
    now: () => 42,
  });
  assert.equal(a.rsn, "Test");
  assert.equal(a.fetchedAt, 42);
  assert.equal(a.via, "direct");
});

test("fetchHiscores maps 404 to not-found without trying the proxy", async () => {
  let calls = 0;
  const fetchImpl = async () => { calls += 1; return { status: 404, ok: false, text: async () => "" }; };
  await assert.rejects(
    fetchHiscores("Nobody", { fetchImpl, directBase: "https://x.test", proxyUrl: "https://p.test" }),
    (e) => e.code === "not-found",
  );
  assert.equal(calls, 1);
});

test("fetchHiscores asks the proxy first when one is configured", async () => {
  const seen = [];
  const fetchImpl = async (url) => {
    seen.push(url);
    return { status: 200, ok: true, text: async () => JSON.stringify(jsonPayload) };
  };
  const a = await fetchHiscores("Test", { fetchImpl, directBase: "https://direct.test/hs", proxyUrl: "https://proxy.test/api" });
  assert.equal(a.via, "proxy");
  assert.deepEqual(seen, ["https://proxy.test/api?player=Test"]);
});

test("fetchHiscores falls back to the direct URL when the proxy is unreachable", async () => {
  const seen = [];
  const fetchImpl = async (url) => {
    seen.push(url);
    if (url.startsWith("https://proxy.test")) throw new TypeError("Failed to fetch");
    return { status: 200, ok: true, text: async () => JSON.stringify(jsonPayload) };
  };
  const a = await fetchHiscores("Test", { fetchImpl, directBase: "https://direct.test/hs", proxyUrl: "https://proxy.test/api" });
  assert.equal(a.via, "direct");
  assert.equal(seen[1], "https://direct.test/hs?player=Test");
});

test("fetchHiscores reports blocked when nothing is reachable", async () => {
  const fetchImpl = async () => { throw new TypeError("Failed to fetch"); };
  await assert.rejects(
    fetchHiscores("Test", { fetchImpl, directBase: "https://direct.test/hs" }),
    (e) => e.code === "blocked",
  );
});

test("invalid names never hit the network", async () => {
  let calls = 0;
  await assert.rejects(
    fetchHiscores("???", { fetchImpl: async () => { calls += 1; }, directBase: "https://x.test" }),
    (e) => e.code === "invalid-name",
  );
  assert.equal(calls, 0);
});

test("proxy url keeps existing query strings", () => {
  assert.equal(proxyRequestUrl("https://p.test/?k=1", "A B"), "https://p.test/?k=1&player=A%20B");
});
