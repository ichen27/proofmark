"""Proofmark's classifier as a small scoring server for a container.

    python -m detecteval.hosted          # needs the "ml" and "serve" dependency groups

    GET  /health   {"ok": true, "ready": false|true}
    POST /score    {"text": "...", "marks": false, "passages_at_most": 12}

``/score`` answers with the same result as the local detector (``detector.build_result``), plus how many
words it covered and scored and how long it took. When asked for ``marks``, each passage also comes with
its sentences and how strongly each is marked as reading AI-written, and with any words that were not
scored, so a page can show the text with its marks.

It differs from ``serve`` in what a container needs: the model loads in this process when the server
starts and stays loaded, because the platform stops the whole container when it is idle; there is no web
page, no MCP endpoint and no second detector.

While the model is loading, ``/score`` answers 503 with ``"starting": true`` at once, so a caller can say
so and try again. If it cannot be loaded, ``/health`` and ``/score`` answer 500 and say so. Requests are
scored one at a time.

Nothing a request carries is kept: no file, no database, and no log line holds any of the text. A failure
is logged by its kind only.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from . import calibration, detector
from .marks import rate_passage
from .textprep import normalise, strip_markdown

Scorer = Callable[[list[str]], list[float]]

MAX_BODY_BYTES = 400_000
MARK_PASSAGES = 4           # marks cost several model runs a passage, so only the first 2,000 words get them
MARK_FROM_PERCENT = 35      # a passage that reads as human-written has nothing worth marking
DETECTOR = "classifier-mirrors"
BATCH = 8                   # texts in one model run
NOT_LOADED = "The model could not be loaded."
log = logging.getLogger("detecteval.hosted")


def in_batches(texts: list[str], score_batch: Scorer, size: int = BATCH) -> list[float]:
    """Scores for ``texts`` in their own order, asked for ``size`` at a time with like lengths together."""
    order = sorted(range(len(texts)), key=lambda index: len(texts[index].split(" ")))
    scores = [0.0] * len(texts)
    for start in range(0, len(order), size):
        chosen = order[start:start + size]
        for index, value in zip(chosen, score_batch([texts[index] for index in chosen]), strict=True):
            scores[index] = value
    return scores


def load_classifier() -> Scorer:
    """The trained classifier, loaded once. Imported here so the tests need no PyTorch.

    The evaluation and the local service pad every text to the full 512 tokens. Here a text runs at its own
    length, beside others of like length: the padding is masked out either way, so the scores are the same
    (``hosted_check`` compares them), and on a container's share of a processor a 75-word run costs a
    fraction of a 500-word one instead of the same.
    """
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    from .classify import MAX_TOKENS
    from .train_classifier import model_dir
    from .worker import RECIPE

    path = model_dir(RECIPE)
    tokenizer = AutoTokenizer.from_pretrained(path)
    model = AutoModelForSequenceClassification.from_pretrained(path).eval()

    def score_batch(batch: list[str]) -> list[float]:
        inputs = tokenizer(batch, return_tensors="pt", padding=True, truncation=True, max_length=MAX_TOKENS)
        with torch.inference_mode():
            logits = model(**inputs).logits.float()
        return [float(value) for value in logits[:, 1] - logits[:, 0]]

    def scorer(texts: list[str]) -> list[float]:
        return in_batches(texts, score_batch)

    scorer(["warm up"])                         # the first run is slow; take it now, not on a request
    return scorer


def score_text(text: str, scorer: Scorer, reference: dict, marks: bool, passages_at_most: int) -> dict:
    """The full answer for one text."""
    started = time.monotonic()
    passages, more = detector.split_passages(text)
    if not passages:
        return detector.too_short()
    notes = []
    if more or len(passages) > passages_at_most:
        passages = passages[:passages_at_most]
        covered = sum(passage["words"] for passage in passages)
        noun = "passage" if len(passages) == 1 else "passages"
        notes.append(f"Only the first {len(passages)} {noun} ({covered} words) were scored.")
    scores = scorer([passage["text"] for passage in passages])
    result = detector.build_result(passages, False, {DETECTOR: scores}, reference, notes)
    words, start = normalise(strip_markdown(text)).split(" "), 0
    for position, (passage, shown) in enumerate(zip(passages, result["passages"], strict=True)):
        scored = len(passage["text"].split(" "))
        if marks:
            likely = shown["detectors"][DETECTOR]["ai_likelihood_percent"]
            checked = position < MARK_PASSAGES and likely >= MARK_FROM_PERCENT
            # Everything a page needs to show the passage: each sentence that was scored, and the words
            # after them that were not (a passage is scored at the longest reference length it fills).
            shown["sentences"] = rate_passage(passage["text"], scorer if checked else None)
            shown["marks"] = [entry for entry in shown["sentences"] if entry["strength"]]
            shown["marks_checked"] = checked
            shown["unscored"] = " ".join(words[start + scored:start + passage["words"]])
        else:
            shown["marks"] = []
        start += passage["words"]
    result["covered_words"] = sum(passage["words"] for passage in passages)
    result["scored_words"] = sum(len(passage["text"].split(" ")) for passage in passages)
    result["seconds"] = round(time.monotonic() - started, 2)
    return result


def refuse(status: int, error: str, **more) -> JSONResponse:
    return JSONResponse({"ok": False, "error": error, **more}, status_code=status,
                        headers={"Cache-Control": "no-store"})


async def read_limited(request: Request, limit: int) -> bytes | None:
    """The request body, or None as soon as it is known to exceed ``limit`` bytes."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        return None
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def create_app(scorer: Scorer | None = None, load: Callable[[], Scorer] | None = None) -> Starlette:
    """The server. With no ``scorer``, ``load`` (by default the real classifier) runs in the background
    when the server starts, and ``/score`` answers "starting" until it has finished."""
    state: dict = {"scorer": scorer, "failed": False}
    reference = calibration.load()
    lock = asyncio.Lock()

    def load_in_background() -> None:
        try:
            state["scorer"] = (load or load_classifier)()
        except Exception as error:  # noqa: BLE001 - the reason must reach the log whatever it is
            # Loading reads only this image's own files, so the message holds no one's text.
            log.error("the model could not be loaded: %s: %s", type(error).__name__, error)
            state["failed"] = True

    @asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        if state["scorer"] is None:
            threading.Thread(target=load_in_background, daemon=True).start()
        yield

    async def health(_: Request) -> JSONResponse:
        if state["failed"]:
            return refuse(500, NOT_LOADED, ready=False)
        return JSONResponse({"ok": True, "ready": state["scorer"] is not None})

    async def score(request: Request) -> JSONResponse:
        if not request.headers.get("content-type", "").lower().startswith("application/json"):
            return refuse(415, "Send the request as application/json.")
        body = await read_limited(request, MAX_BODY_BYTES)
        if body is None:
            return refuse(413, "The text is too long; send at most about 60,000 words.")
        try:
            payload = json.loads(body)
            text, marks = payload["text"], payload.get("marks", False)
            at_most = payload.get("passages_at_most", detector.MAX_PASSAGES)
            if not isinstance(text, str) or not isinstance(marks, bool) or type(at_most) is not int:
                raise TypeError
            if not 1 <= at_most <= detector.MAX_PASSAGES:
                raise ValueError
        except (json.JSONDecodeError, KeyError, TypeError, ValueError, AttributeError):
            return refuse(400, 'Send JSON like {"text": "...", "marks": false, "passages_at_most": 12}, '
                               f"with passages_at_most from 1 to {detector.MAX_PASSAGES}.")
        scorer_now = state["scorer"]
        if state["failed"]:
            return refuse(500, NOT_LOADED)
        if scorer_now is None:
            return refuse(503, "The detector is starting.", starting=True)
        async with lock:
            try:
                result = await run_in_threadpool(score_text, text, scorer_now, reference, marks, at_most)
            except Exception as error:  # noqa: BLE001 - whatever it is, the caller gets a plain sentence
                # The kind of failure only: an exception's message can quote the text it was given.
                log.error("scoring failed: %s", type(error).__name__)
                return refuse(500, "Could not score the text.")
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    return Starlette(routes=[Route("/health", health), Route("/score", score, methods=["POST"])],
                     lifespan=lifespan)


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    uvicorn.run(create_app(), host="0.0.0.0", port=int(os.environ.get("PORT", "8080")),
                log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
