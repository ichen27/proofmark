import assert from "node:assert/strict";
import { test } from "node:test";
import { handle, restore, SLEEP_AFTER_MS } from "../src/detector.js";

/** A stand-in for the Durable Object's container that records what is asked of it. */
function container({ running, health }) {
  const seen = { started: [], timeouts: [], fetched: [], monitored: 0 };
  return {
    seen,
    running,
    images: { base: "the-image" },
    start: (options) => seen.started.push(options),
    setInactivityTimeout: async (ms) => seen.timeouts.push(ms),
    monitor: () => {
      seen.monitored += 1;
      return new Promise(() => {});
    },
    getTcpPort: (port) => ({
      fetch: async (input, init) => {
        const request = input instanceof Request ? input : new Request(input, init);
        seen.fetched.push({ port, url: request.url, method: request.method });
        if (new URL(request.url).pathname === "/health") return health();
        return Response.json({ ok: true, echoed: await request.text() });
      },
    }),
  };
}

const score = () =>
  new Request("https://detector/score", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ text: "hello" }),
  });

test("a request that finds the container asleep starts it and is told it is starting", async () => {
  const made = container({ running: false });
  const response = await handle(made, score());
  assert.equal(response.status, 503);
  assert.deepEqual(await response.json(), { ok: false, starting: true, error: "The detector is starting." });
  assert.deepEqual(made.seen.started, [{ image: "the-image", instance: "standard-1", enableInternet: false }]);
  assert.deepEqual(made.seen.timeouts, [SLEEP_AFTER_MS]);
  assert.deepEqual(made.seen.fetched, []);
});

test("the container is never watched for its exit, which can keep it awake past its timer", async () => {
  const asleep = container({ running: false });
  await handle(asleep, score());
  const awake = container({ running: true, health: () => Response.json({ ok: true, ready: true }) });
  await handle(awake, score());
  await restore(awake);
  assert.equal(asleep.seen.monitored + awake.seen.monitored, 0);
});

test("a request to a ready container is passed on with its method and body", async () => {
  const made = container({ running: true, health: () => Response.json({ ok: true, ready: true }) });
  const response = await handle(made, score());
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { ok: true, echoed: '{"text":"hello"}' });
  assert.deepEqual(made.seen.fetched, [
    { port: 8080, url: "http://container/health", method: "GET" },
    { port: 8080, url: "http://container/score", method: "POST" },
  ]);
  assert.deepEqual(made.seen.started, []);
});

test("a container whose server is not answering yet is starting", async () => {
  const made = container({
    running: true,
    health: () => {
      throw new Error("connection refused");
    },
  });
  const response = await handle(made, score());
  assert.equal(response.status, 503);
  assert.equal((await response.json()).starting, true);
  assert.equal(made.seen.fetched.length, 1);
});

test("a server that could not load its model is a failure, not starting", async () => {
  const made = container({
    running: true,
    health: () => Response.json({ ok: false, ready: false }, { status: 500 }),
  });
  const response = await handle(made, score());
  assert.equal(response.status, 500);
  assert.deepEqual(await response.json(), { ok: false, error: "The detector could not load its model." });
  assert.equal(made.seen.fetched.length, 1);
});

test("the sleep timer is restored only beside a running container", async () => {
  const awake = container({ running: true });
  await restore(awake);
  assert.deepEqual(awake.seen.timeouts, [SLEEP_AFTER_MS]);
  const asleep = container({ running: false });
  await restore(asleep);
  await restore(undefined);
  assert.deepEqual(asleep.seen.timeouts, []);
});

test("the timer is ten minutes", () => {
  assert.equal(SLEEP_AFTER_MS, 600_000);
});
