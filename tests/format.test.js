import test from "node:test";
import assert from "node:assert/strict";
import { compact, full } from "../js/format.js";

test("compact formats rates", () => {
  assert.equal(compact(3561172), "3.56M");
  assert.equal(compact(12_000_000), "12M");
  assert.equal(compact(35800), "35.8k");
  assert.equal(compact(110000), "110k");
  assert.equal(compact(13000), "13k");
  assert.equal(compact(950), "950");
  assert.equal(compact(null), "—");
});

test("full adds separators", () => {
  assert.equal(full(3561172), "3,561,172");
  assert.equal(full(undefined), "—");
});
