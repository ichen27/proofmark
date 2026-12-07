// slice-detector: Proofmark's classifier in a container, for Slice OS.
//
// This Worker has no public address (see wrangler.jsonc). Slice OS reaches it through a service
// binding and asks POST /score or GET /health; the Worker hands those to the one container and
// answers 404 to everything else without waking it.
//
// A request that finds the container asleep starts it and is answered at once with 503 and
// "starting": true, so the caller can say so and try again. The server inside answers the same way
// while it loads the model. The container sleeps ten minutes after the Durable Object goes quiet,
// which was 12 and 15 minutes after the last request in two measurements.
// Nothing a request carries is logged here.
import { DurableObject } from "cloudflare:workers";
import { handle, restore } from "./detector.js";
import { route } from "./route.js";

const INSTANCE = "detector";

export class Detector extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    void ctx.blockConcurrencyWhile(() => restore(ctx.container));
  }

  fetch(request) {
    return handle(this.ctx.container, request);
  }
}

export default {
  async fetch(request, env) {
    if (!route(request)) {
      return Response.json(
        { ok: false, error: "There is nothing at this address." },
        { status: 404, headers: { "Cache-Control": "no-store" } },
      );
    }
    return env.DETECTOR.getByName(INSTANCE).fetch(request);
  },
};
