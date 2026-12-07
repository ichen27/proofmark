// What the Durable Object does with its container, kept apart from index.js so it can be tested
// without the Workers runtime.
//
// The container is not watched with monitor(). Cloudflare's documentation says a pending monitor()
// can keep the Durable Object active for up to 15 minutes, and the sleep timer only starts once the
// Durable Object is inactive. Watching was only for a log line, which is not worth a container that
// may stay awake, and be paid for, that much longer. Removing it did not measurably shorten the time
// awake (12 minutes with the watch, 15 without, one measurement each), so this is a precaution.

export const PORT = 8080;
/** How long the container stays up after the Durable Object goes quiet. */
export const SLEEP_AFTER_MS = 10 * 60 * 1000;
/** How long the container's server gets to answer a readiness check. */
export const READY_WITHIN_MS = 1500;
// 1/2 vCPU and 4 GiB. The server uses about 600 MiB.
export const SIZE = "standard-1";

const json = (status, body) =>
  Response.json(body, { status, headers: { "Cache-Control": "no-store" } });
const starting = () =>
  json(503, { ok: false, starting: true, error: "The detector is starting." });

/** Restore the sleep timer when the Durable Object restarts beside a container that is running. */
export async function restore(container) {
  if (container?.running) await container.setInactivityTimeout(SLEEP_AFTER_MS);
}

/** Answer one request for /score or /health, starting the container if it is asleep. */
export async function handle(container, request) {
  if (!container.running) {
    // The image is the one built from this folder's Dockerfile (wrangler.jsonc). No Internet access:
    // the server needs none.
    container.start({ image: container.images.base, instance: SIZE, enableInternet: false });
    await container.setInactivityTimeout(SLEEP_AFTER_MS);
    return starting();
  }
  const port = container.getTcpPort(PORT);
  try {
    const ready = await port.fetch("http://container/health", {
      signal: AbortSignal.timeout(READY_WITHIN_MS),
    });
    await ready.body?.cancel();
    // The server answers 200 while it loads. Anything else means it could not load the model, and
    // waiting will not help.
    if (!ready.ok) return json(500, { ok: false, error: "The detector could not load its model." });
  } catch {
    return starting();
  }
  const { pathname } = new URL(request.url);
  const forwarded = new Request(`http://container${pathname}`, request);
  forwarded.headers.delete("host");
  return port.fetch(forwarded);
}
