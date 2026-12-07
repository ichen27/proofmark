# Hosted detector: the classifier in a Cloudflare container

This folder runs Proofmark's trained classifier as a scoring service on Cloudflare, so an app can use
it without anyone's own computer being on. It was built for a Slice OS app, AI Text Check, and is
deployed by hand by this repository's maintainer.

**Status (7 December 2026):** built and checked on one machine; not yet deployed. Start-up time and
speed on Cloudflare have not been measured. The figures under "Speed" are from a local container.

## What it is

- **A container** ([Dockerfile](Dockerfile)) that runs `python -m detecteval.hosted`: the same passage
  splitting, classifier and score-to-likelihood curve as the local detector, with no web page, no MCP
  endpoint and no second detector.
- **A Worker** ([src/index.js](src/index.js)) named `slice-detector` that owns the container. It has no
  public address. Another Worker on the same account reaches it through a service binding.

| Address | Does |
|---|---|
| `POST /score` | Scores `{"text": "...", "marks": false, "passages_at_most": 12}`. |
| `GET /health` | `{"ok": true, "ready": true}` once the model has loaded. |

`/score` answers with the local detector's result (see the main README) and these additions:

- `covered_words` and `scored_words`: how many words the passages span, and how many of those were
  scored. They differ because a passage is scored at the longest reference length it fills: 200 words
  are scored on their first 150.
- `seconds`: how long it took.
- `marks` on each passage: the sentences to highlight, as `{"sentence": "...", "strength": 1 or 2}`.
  Empty unless the request asks for marks.

A request with `"marks": true` also gets, on each passage, what a page needs to show the text:

- `sentences`: every scored sentence in order, as `{"sentence": "...", "strength": 0, 1 or 2}`.
- `unscored`: the words of the passage after the scored ones, or an empty string.
- `marks_checked`: whether marks were looked for. They are for the first four passages only, and only
  for a passage at 35% or more; elsewhere every strength is 0 and this is `false`.

**What a mark means.** The classifier judges a stretch of text, not a sentence. A sentence is marked when
the run of about 75 words around it reads as AI-written on its own, and strongly marked when it does so
clearly. So marks show which parts of a text read as AI-written; they cannot single out one sentence
inside such a part. On 120 held-out texts made of a human half and an AI half, 82% of marked sentences
and 97% of strongly marked ones lay in the AI half, and 93% of the AI half's sentences were marked
([results/marks.md](../../results/marks.md)). Those texts change hands once, at the middle; a text that
switches every few sentences will be marked less exactly. A human text the classifier gets wrong is
marked like any other: marks are not a second opinion on the score.

While the container is waking or the model is loading, every request is answered at once with status
503 and `"starting": true`. Ask again a few seconds later. If the model cannot be loaded at all, the
answer is status 500 and says so; waiting will not help. The container sleeps after ten quiet minutes.

One request costs at most 12 model runs for its passages and 48 more for each of the four passages that
can carry marks.

**Nothing is kept.** The service has no database and writes no file, and no log line holds any of the
text. A failure is logged by its kind only.

## Build and check it on your machine

You need Docker, and the trained classifier in `RAW_DATA_DIR/models/mirrors` (release v0.3.0, see
Artifacts in the main README).

```sh
./build-context.sh                                   # copies code, reference scores and weights into context/
docker build -t slice-detector:local .
docker run --rm -p 8080:8080 --memory 4g slice-detector:local
```

In another terminal, from the repository root:

```sh
curl -s http://127.0.0.1:8080/health                 # wait for "ready": true
uv run python -m detecteval.hosted_check http://127.0.0.1:8080
```

`hosted_check` posts 50 held-out texts and fails if any score differs from the committed scores by more
than 0.01. On 7 December 2026 the largest difference was 0.0001.

## Speed

Measured on 7 December 2026 in a local container held to half a processor and 4 GiB, on a Mac mini
(Linux on ARM). Cloudflare's machines are different, so treat these as a rough guide until the deployed
service has been timed.

| Text | Score only | Score and marks |
|---|---|---|
| 75 words | 2.0 s | 3.7 s |
| 300 words | 3.9 s | 15.0 s |
| 500 words | 4.7 s | 25.1 s |
| 3,000 words | 27.9 s | 116 s |

The model was ready 14 seconds after the container started, and the container used about 560 MiB.
Marks are the slow part, so a caller that wants an answer quickly should ask for the score first and
the marks second.

`context/` holds the weights and is ignored by Git. `./build-context.sh --with-private-reference` also
copies a private human reference (one writer's score list, numbers only) into the image. Use it only with
that writer's agreement; the default image has the public reference only.

## Deploy

```sh
./build-context.sh
npx wrangler@4 deploy            # needs Docker running and a Cloudflare API token for the account
```

Wrangler builds the image for Cloudflare's machines, uploads it and deploys the Worker. To let another
Worker call it, add a service binding to `slice-detector` in that Worker's configuration.

## Cost

Cloudflare bills a container for the time it is awake. At the size set in `src/index.js` (1/2 vCPU,
4 GiB) that is about 7 US cents an hour at the prices published in December 2026, after the monthly
allowance included in the Workers Paid plan. Asleep, it costs nothing.

## Checks

```sh
node --test test/route.test.mjs                      # which requests reach the container
```

The server itself is tested in `tests/test_hosted.py` with a stand-in for the model.
