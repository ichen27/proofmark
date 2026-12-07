// Local only (wrangler dev on 127.0.0.1): passes requests to the deployed slice-detector through a
// remote service binding, so the mini can time it. Never deployed.
export default {
  async fetch(request, env) {
    const { pathname } = new URL(request.url);
    return env.DETECTOR.fetch(new Request(`https://detector${pathname}`, request));
  },
};
