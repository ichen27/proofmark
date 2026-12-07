// slice-detector: Proofmark's classifier in a container, for Slice OS.
//
// This Worker has no public address (see wrangler.jsonc). Slice OS reaches it through a service
// binding and asks POST /score or GET /health; the Worker hands those to the one container and
// answers 404 to everything else without waking it.
//
// The container sleeps after ten quiet minutes. A request that finds it asleep starts it and is
// answered at once with 503 and "starting": true, so the caller can say so and try again. The
// server inside answers the same way while it loads the model. Nothing a request carries is
// logged here.
import { DurableObject } from "cloudflare:workers";
import { route } from "./route.js";

const PORT = 8080;
const SLEEP_AFTER_MS = 10 * 60 * 1000;
/** How long the container's server gets to answer a readiness check. */
const READY_WITHIN_MS = 1500;
const INSTANCE = "detector";
// 1/2 vCPU and 4 GiB. The model needs about 1.5 GiB while it works.
const SIZE = "standard-1";

const json = (status, body) =>
  Response.json(body, { status, headers: { "Cache-Control": "no-store" } });
const starting = () =>
  json(503, { ok: false, starting: true, error: "The detector is starting." });

export class Detector extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.monitoring = undefined;
    const container = ctx.container;
    if (container?.running) {
      // Restore the sleep timer and exit monitoring after the Durable Object restarts.
      void ctx.blockConcurrencyWhile(() => container.setInactivityTimeout(SLEEP_AFTER_MS));
      this.observeExit();
    }
  }

  async fetch(request) {
    const container = this.ctx.container;
    if (!container.running) {
      // The image is the one built from this folder's Dockerfile (wrangler.jsonc). No Internet
      // access: the server needs none.
      container.start({ image: container.images.base, instance: SIZE, enableInternet: false });
      this.observeExit();
      await container.setInactivityTimeout(SLEEP_AFTER_MS);
      return starting();
    }
    const port = container.getTcpPort(PORT);
    try {
      const ready = await port.fetch("http://container/health", {
        signal: AbortSignal.timeout(READY_WITHIN_MS),
      });
      await ready.body?.cancel();
      // The server answers 200 while it loads. Anything else means it could not load the model,
      // and waiting will not help.
      if (!ready.ok) return json(500, { ok: false, error: "The detector could not load its model." });
    } catch {
      return starting();
    }
    const url = new URL(request.url);
    const forwarded = new Request(`http://container${url.pathname}`, request);
    forwarded.headers.delete("host");
    return port.fetch(forwarded);
  }

  observeExit() {
    if (this.monitoring) return;
    this.monitoring = this.ctx.container
      .monitor()
      .then(() => console.log("The detector's container stopped."))
      .catch((error) => console.error("The detector's container failed:", error?.name ?? "error"))
      .finally(() => {
        this.monitoring = undefined;
      });
    this.ctx.waitUntil(this.monitoring);
  }
}

export default {
  async fetch(request, env) {
    if (!route(request)) return json(404, { ok: false, error: "There is nothing at this address." });
    return env.DETECTOR.getByName(INSTANCE).fetch(request);
  },
};
