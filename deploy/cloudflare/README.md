# Hosted detector: the classifier in a Cloudflare container

This folder runs Proofmark's trained classifier as a scoring service on Cloudflare, so an app can use
it without anyone's own computer being on. It was built for a Slice OS app, AI Text Check, and is
deployed by hand by this repository's maintainer.

**Status (7 December 2026):** deployed as the Worker `slice-detector`, and timed and checked there
(see "Speed"). Nothing calls it yet: the path through Slice OS and the app are not built.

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
answer is status 500 and says so; waiting will not help. The container sleeps on a ten-minute timer
that starts when the Worker's Durable Object goes quiet. Measured twice, that was 12 and 15 minutes
after the last request.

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

Measured on the deployed service on 7 December 2026, at the size set in `src/detector.js`
(`standard-1`: 1/2 vCPU, 4 GiB), with `hosted_time` through the local probe described below. Seconds
for the whole round trip from the maintainer's machine; the fastest of two runs.

| Text | Score only | Score and marks |
|---|---|---|
| 75 words | 0.2 s | 0.5 s |
| 300 words | 0.9 s | 3.8 s |
| 500 words | 1.1 s | 6.4 s |
| 3,000 words | 9.2 s | 30 s |

- **From asleep to a first answer: 11.5 seconds**, and 24.7 seconds for the first start after a deploy,
  when the new image has to be fetched (one measurement each). During that time every request is
  answered at once with "starting".
- **Scores match:** `hosted_check` against the deployed service, 50 held-out texts, largest difference
  from the committed scores 0.0001.
- Marks are several times the cost of the score, so a caller that wants an answer quickly should ask
  for the score first and the marks second.

For comparison, a local container on a Mac mini held to half a processor (Linux on ARM) was about
four times slower: 4.7 s and 25 s for 500 words. Do not size anything from a local run.

### Timing and checking the deployed service yourself

`slice-detector` has no public address, so there is nothing to point a tool at. [probe/](probe/) is a
Worker that runs only on your machine and reaches the deployed one through a remote service binding:

```sh
cd probe && npx wrangler@4 dev --ip 127.0.0.1 --port 8799      # needs a Cloudflare API token for the account
```

Then, from the repository root:

```sh
uv run python -m detecteval.hosted_time http://127.0.0.1:8799          # add --wake after 15 quiet minutes
uv run python -m detecteval.hosted_check http://127.0.0.1:8799
```

Do not deploy the probe.

## Deploy

```sh
./build-context.sh
npx wrangler@4 deploy            # needs Docker running and a Cloudflare API token for the account
```

Wrangler builds the image for Cloudflare's machines, uploads it and deploys the Worker. The upload
signs Docker in to Cloudflare's registry, so Docker must be able to keep a sign-in: if a push fails with
"no basic auth credentials" right after "Login Succeeded", your Docker configuration is discarding
them. To let another
Worker call it, add a service binding to `slice-detector` in that Worker's configuration.

## Cost

Cloudflare bills a container while it is awake: memory and disk for the size it was given, and
processor time only while it is working. At `standard-1` and the prices published in December 2026
that is about 3.8 US cents for an hour awake and idle, and up to 7.4 cents for an hour of constant
scoring. Asleep, it costs nothing. The Workers Paid plan includes a monthly allowance (25 GiB-hours
of memory, 375 vCPU-minutes) shared by every container on the account, worth about six awake hours
at this size.

One check on its own costs just under a cent, nearly all of it the 12 to 15 minutes the container
then stays awake. A shorter timer (`SLEEP_AFTER_MS` in `src/detector.js`) would lower that and make
waits for a waking container more common. Anything that calls the service on a schedule keeps it awake: left awake
all month it costs about 28 dollars idle.

## Checks

```sh
npm test          # which requests reach the container, and how it is started, checked and left to sleep
```

The server itself is tested in `tests/test_hosted.py` with a stand-in for the model.
