"""Check that a running hosted server gives the scores this repository committed.

    python -m detecteval.hosted_check http://127.0.0.1:8080 [--count 50]

Posts held-out long-set texts, spread over the four lengths, to the server's /score and compares the
classifier score it returns with results/detectors/classifier-mirrors.jsonl. Prints how many texts it
compared, the largest difference and the seconds per text, and exits with an error if any difference is
over 0.01. It prints no text.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
import urllib.request

from . import compare, config
from .items import long_items
from .textprep import normalise, strip_markdown

DETECTOR = "classifier-mirrors"
TOLERANCE = 0.01


def sample(items: list[dict], count: int, seed: int) -> list[dict]:
    """``count`` items in a seeded order, taken in turn from each length so all lengths are covered."""
    rng = random.Random(seed)
    by_rung: dict[int, list[dict]] = {}
    for item in sorted(items, key=lambda item: item["key"]):
        by_rung.setdefault(item["rung"], []).append(item)
    for group in by_rung.values():
        rng.shuffle(group)
    out: list[dict] = []
    while len(out) < count and any(by_rung.values()):
        for rung in sorted(by_rung):
            if by_rung[rung] and len(out) < count:
                out.append(by_rung[rung].pop())
    return out


def largest_difference(pairs: list[tuple[float, float]]) -> float:
    return round(max((abs(expected - got) for expected, got in pairs), default=0.0), 4)


def post(address: str, payload: dict, timeout: float = 300) -> dict:
    request = urllib.request.Request(address.rstrip("/") + "/score", data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - an address the caller gave
        return json.load(response)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("address", help="where the server is, such as http://127.0.0.1:8080")
    parser.add_argument("--count", type=int, default=50)
    args = parser.parse_args()
    texts, committed = compare.load_texts(), compare.load_scores()[DETECTOR]
    # Only texts the server will score exactly as the evaluation did: held out, and unchanged by its clean-up.
    usable = [item for item in long_items() if item["key"] in committed and texts[item["key"]]["split"] == "test"
              and normalise(strip_markdown(item["text"])) == item["text"]]
    pairs, seconds = [], []
    for item in sample(usable, args.count, config.SEED):
        started = time.monotonic()
        result = post(args.address, {"text": item["text"]})
        seconds.append(time.monotonic() - started)
        passages = result.get("passages") or []
        if not result.get("ok") or len(passages) != 1 or passages[0]["scored_at_words"] != item["rung"]:
            sys.exit(f"{item['key']}: the server did not score this as one passage of {item['rung']} words")
        pairs.append((committed[item["key"]], passages[0]["detectors"][DETECTOR]["score"]))
    worst = largest_difference(pairs)
    print(f"texts compared: {len(pairs)}")
    print(f"largest difference: {worst}")
    print(f"seconds per text: {sum(seconds) / max(1, len(seconds)):.2f} (slowest {max(seconds, default=0):.2f})")
    if not pairs or worst > TOLERANCE:
        sys.exit(f"scores differ by more than {TOLERANCE}")


if __name__ == "__main__":
    main()
