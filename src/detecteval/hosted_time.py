"""Time a running hosted server: how long it takes to wake, and to score texts of several lengths.

    python -m detecteval.hosted_time http://127.0.0.1:8799 [--wake]

Posts held-out AI texts from the long set of 75, 300 and 500 words, then one of 3,000 words, each with
and without marks, and prints the seconds for the round trip and the seconds the server reports. With
``--wake`` it first asks until the server stops answering "starting" and prints how long that took: run
it after the server has been left alone long enough to sleep. It prints no text.

For the deployed service, which has no public address, point it at the local probe in
deploy/cloudflare/probe (see deploy/cloudflare/README.md).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

from . import compare
from .items import long_items

LENGTHS = (75, 300, 500)
LONG_WORDS = 3000
WAKE_WITHIN = 600           # seconds to keep asking a server that says it is starting


def one_of_each(items: list[dict], lengths: tuple[int, ...]) -> dict[int, dict]:
    """For each length, the item of that length that comes first by key."""
    chosen = {}
    for length in lengths:
        found = sorted((item for item in items if item["rung"] == length), key=lambda item: item["key"])
        if not found:
            raise ValueError(f"no text of {length} words")
        chosen[length] = found[0]
    return chosen


def long_text(items: list[dict], words: int) -> str:
    """The longest texts joined in key order and cut to ``words`` words."""
    longest = max(item["rung"] for item in items)
    joined = " ".join(item["text"] for item in sorted(items, key=lambda item: item["key"]) if item["rung"] == longest)
    return " ".join(joined.split()[:words])


def ask(address: str, payload: dict, timeout: float = 300) -> tuple[int, dict, float]:
    """Status, JSON answer and seconds for one POST to /score."""
    request = urllib.request.Request(address.rstrip("/") + "/score", data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - the caller's address
            return response.status, json.load(response), time.monotonic() - started
    except urllib.error.HTTPError as error:
        try:
            answer = json.loads(error.read())
        except ValueError:
            answer = {}
        return error.code, answer, time.monotonic() - started


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("address", help="where the server is, such as http://127.0.0.1:8799")
    parser.add_argument("--wake", action="store_true", help="first time how long a sleeping server takes to answer")
    args = parser.parse_args()
    texts = compare.load_texts()
    machine = [item for item in long_items()
               if texts[item["key"]]["split"] == "test" and texts[item["key"]]["label"] == "ai"]
    chosen = one_of_each(machine, LENGTHS)
    if args.wake:
        started = time.monotonic()
        while True:
            status, answer, _ = ask(args.address, {"text": chosen[LENGTHS[0]]["text"]})
            waited = time.monotonic() - started
            if status == 200:
                print(f"asleep to first answer: {waited:.1f} s")
                break
            if not answer.get("starting") or waited > WAKE_WITHIN:
                sys.exit(f"stopped after {waited:.1f} s with status {status}")
            time.sleep(2)
    for length, item in chosen.items():
        for marks in (False, True):
            runs = [ask(args.address, {"text": item["text"], "marks": marks}) for _ in range(2)]
            if any(status != 200 for status, _, _ in runs):
                sys.exit(f"{length} words: status {[status for status, _, _ in runs]}")
            print(f"{length} words, marks {'on' if marks else 'off'}: "
                  f"{min(took for _, _, took in runs):.2f} s round trip, "
                  f"{min(answer['seconds'] for _, answer, _ in runs):.2f} s in the server")
    for marks in (False, True):
        status, answer, took = ask(args.address, {"text": long_text(machine, LONG_WORDS), "marks": marks})
        if status != 200:
            sys.exit(f"{LONG_WORDS} words: status {status}")
        print(f"{LONG_WORDS} words, marks {'on' if marks else 'off'}: {took:.1f} s round trip, "
              f"{answer['seconds']:.1f} s in the server, {len(answer['passages'])} passages")


if __name__ == "__main__":
    main()
