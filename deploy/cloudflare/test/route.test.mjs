import assert from "node:assert/strict";
import { test } from "node:test";
import { route } from "../src/route.js";

const ask = (method, path) => route(new Request(`https://detector${path}`, { method }));

test("a text to score is passed on", () => {
  assert.equal(ask("POST", "/score"), "score");
});

test("a health check is passed on", () => {
  assert.equal(ask("GET", "/health"), "health");
});

test("nothing else reaches the container", () => {
  assert.equal(ask("GET", "/score"), null);
  assert.equal(ask("POST", "/health"), null);
  assert.equal(ask("POST", "/score/x"), null);
  assert.equal(ask("POST", "/score/"), null);
  assert.equal(ask("GET", "/"), null);
  assert.equal(ask("DELETE", "/score"), null);
});
