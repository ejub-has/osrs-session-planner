import { test } from "node:test";
import assert from "node:assert/strict";
import worker from "../proxy/cloudflare-worker.js";

const ENV = { ALLOWED_ORIGIN: "https://ejub-has.github.io" };
const req = (qs, { origin = ENV.ALLOWED_ORIGIN, method = "GET" } = {}) =>
  new Request(`https://proxy.example/?${qs}`, { method, headers: origin ? { Origin: origin } : {} });

function stubFetch(status, body) {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), init });
    return new Response(body, { status });
  };
  return calls;
}

test("forwards a valid name and echoes the allowed origin", async () => {
  const calls = stubFetch(200, '{"skills":[]}');
  const res = await worker.fetch(req("player=Some_Name"), ENV);
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("access-control-allow-origin"), ENV.ALLOWED_ORIGIN);
  assert.equal(await res.text(), '{"skills":[]}');
  assert.match(calls[0].url, /index_lite\.json\?player=Some%20Name$/);
  assert.match(calls[0].init.headers["User-Agent"], /osrs-session-planner/);
});

test("rejects other origins, bad names and non-GET methods without calling upstream", async () => {
  const calls = stubFetch(200, "{}");
  assert.equal((await worker.fetch(req("player=Zezima", { origin: "https://evil.example" }), ENV)).status, 403);
  assert.equal((await worker.fetch(req("player=Zezima", { origin: "" }), ENV)).status, 403);
  assert.equal((await worker.fetch(req("player=../../etc"), ENV)).status, 400);
  assert.equal((await worker.fetch(req("player=ThirteenChars1"), ENV)).status, 400);
  assert.equal((await worker.fetch(req("player=Zezima", { method: "POST" }), ENV)).status, 405);
  assert.equal(calls.length, 0);
});

test("passes a 404 through with an empty body", async () => {
  stubFetch(404, "not found page");
  const res = await worker.fetch(req("player=Nobody"), ENV);
  assert.equal(res.status, 404);
  assert.equal(await res.text(), "");
});

test("answers the CORS preflight", async () => {
  const res = await worker.fetch(req("", { method: "OPTIONS" }), ENV);
  assert.equal(res.status, 204);
  assert.equal(res.headers.get("access-control-allow-methods"), "GET");
});

test("refuses everything when no origin is configured", async () => {
  stubFetch(200, "{}");
  assert.equal((await worker.fetch(req("player=Zezima"), {})).status, 403);
});
