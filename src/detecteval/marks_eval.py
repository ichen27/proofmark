"""Measure the two ways of marking sentences on texts where the right answer is known.

    python -m detecteval.marks_eval          # needs the "ml" dependency group and the trained classifier

Each test text is stitched from 250 words of a human document and 250 words of an AI document, in both
orders, so every sentence is known to come from the human or the AI half. A good marking method puts its
marks in the AI half. For each method the two bars (``WEAK`` and ``STRONG`` in ``marks``) are chosen on
pairs from the calib half of the long set and everything is reported on pairs from the test half. Human
documents on their own are the control: how often a human text that crosses the 35% line gets a mark.

Writes results/marks.json and results/marks.md. Neither holds any text.
"""
from __future__ import annotations

import argparse
import json
import random
import time
from collections.abc import Callable

from . import config, marks
from .calibration import likelihood, probability_curve
from .hosted import MARK_FROM_PERCENT
from .textprep import normalise, rung_text, strip_markdown

HALF_WORDS = 250
PAIRS_AT_MOST = 60
WEAK_PRECISION = 0.80           # share of marked sentences that must lie in the AI half
STRONG_PRECISION = 0.95
METHODS = ("leave_one_out", "windows")


def rates(values: list[float], in_ai: list[bool], bar: float) -> dict:
    """How many sentences a bar marks, and how many of those lie in the AI half."""
    marked = [inside for value, inside in zip(values, in_ai, strict=True) if value >= bar]
    return {"marked": len(marked), "in_ai": sum(marked),
            "precision": sum(marked) / len(marked) if marked else None,
            "recall": sum(marked) / sum(in_ai) if any(in_ai) else None}


def choose_bar(values: list[float], in_ai: list[bool], precision: float) -> float | None:
    """The lowest bar at which at least ``precision`` of the marked sentences lie in the AI half."""
    for bar in sorted(set(values)):
        found = rates(values, in_ai, bar)
        if found["precision"] is not None and found["precision"] >= precision:
            return bar
    return None


def stitch(human: str, machine: str, ai_first: bool) -> tuple[list[str], list[bool]]:
    """The sentences of one stitched text and, for each, whether it comes from the AI half."""
    human_part, machine_part = marks.split_sentences(human), marks.split_sentences(machine)
    if ai_first:
        return machine_part + human_part, [True] * len(machine_part) + [False] * len(human_part)
    return human_part + machine_part, [False] * len(human_part) + [True] * len(machine_part)


def pairs(humans: list, machines: list, at_most: int, seed: int) -> list[tuple]:
    """Each human text with one AI text, shuffled by ``seed``, at most ``at_most`` pairs."""
    rng = random.Random(seed)
    humans, machines = list(humans), list(machines)
    rng.shuffle(humans)
    rng.shuffle(machines)
    return list(zip(humans, machines, strict=False))[:at_most]


def half(text: str) -> str | None:
    return rung_text(normalise(strip_markdown(text)), HALF_WORDS, config.RUNG_FILL)


def measure(scorer: Callable[[list[str]], list[float]], curve) -> dict:
    """Values of both methods for every stitched text, and the control passages, per split."""
    with open(config.DATA_DIR / "long_set.jsonl") as handle:
        rows = [json.loads(line) for line in handle]
    out: dict = {}
    for offset, split in enumerate(("calib", "test")):
        humans = [row for row in rows if row["split"] == split and row["label"] == "human" and half(row["text"])]
        machines = [row for row in rows if row["split"] == split and row["label"] == "ai" and half(row["text"])]
        stitched, runs, seconds = [], dict.fromkeys(METHODS, 0), dict.fromkeys(METHODS, 0.0)
        for human, machine in pairs(humans, machines, PAIRS_AT_MOST, config.SEED + 40 + offset):
            for ai_first in (False, True):
                sentences, in_ai = stitch(half(human["text"]), half(machine["text"]), ai_first)
                entry = {"in_ai": in_ai, "ai_first": ai_first}
                for method in METHODS:
                    calls: list[int] = []

                    def counted(texts: list[str], calls=calls) -> list[float]:
                        calls.append(len(texts))
                        return scorer(texts)

                    started = time.monotonic()
                    entry[method] = getattr(marks, method)(sentences, counted)
                    seconds[method] += time.monotonic() - started
                    runs[method] += sum(calls)
                entry["percent"] = round(100 * likelihood(curve, scorer([" ".join(sentences)])[0]))
                stitched.append(entry)
        control = []
        for human in humans[:PAIRS_AT_MOST * 2]:
            text = rung_text(normalise(strip_markdown(human["text"])), config.LONG_MAX_WORDS, config.RUNG_FILL)
            if text is None:
                continue
            percent = round(100 * likelihood(curve, scorer([text])[0]))
            entry = {"percent": percent}
            if percent >= MARK_FROM_PERCENT:
                sentences = marks.split_sentences(text)
                entry.update({method: getattr(marks, method)(sentences, scorer) for method in METHODS})
            control.append(entry)
        out[split] = {"stitched": stitched, "control": control,
                      "runs_per_text": {method: runs[method] / len(stitched) for method in METHODS},
                      "seconds_per_text": {method: seconds[method] / len(stitched) for method in METHODS}}
    return out


def pooled(texts: list[dict], method: str) -> tuple[list[float], list[bool]]:
    """Every sentence of the stitched texts that would show marks (35% or more)."""
    shown = [text for text in texts if text["percent"] >= MARK_FROM_PERCENT]
    return ([value for text in shown for value in text[method]],
            [inside for text in shown for inside in text["in_ai"]])


def analyse(measured: dict) -> dict:
    out: dict = {"half_words": HALF_WORDS, "weak_precision": WEAK_PRECISION, "strong_precision": STRONG_PRECISION,
                 "texts": {split: len(measured[split]["stitched"]) for split in measured},
                 "texts_shown_marks": {split: sum(text["percent"] >= MARK_FROM_PERCENT
                                                  for text in measured[split]["stitched"]) for split in measured},
                 "methods": {}}
    for method in METHODS:
        weak = choose_bar(*pooled(measured["calib"]["stitched"], method), WEAK_PRECISION)
        strong = choose_bar(*pooled(measured["calib"]["stitched"], method), STRONG_PRECISION)
        values, in_ai = pooled(measured["test"]["stitched"], method)
        control = [entry for entry in measured["test"]["control"] if method in entry]
        entry = {"weak": weak, "strong": strong,
                 "test_weak": rates(values, in_ai, weak) if weak is not None else None,
                 "test_strong": rates(values, in_ai, strong) if strong is not None else None,
                 "control_texts": len(measured["test"]["control"]),
                 "control_texts_at_35": len(control),
                 "control_texts_marked": (sum(any(value >= weak for value in item[method]) for item in control)
                                          if weak is not None else None),
                 "runs_per_text": round(measured["test"]["runs_per_text"][method], 1),
                 "seconds_per_text": round(measured["test"]["seconds_per_text"][method], 2)}
        out["methods"][method] = entry
    return out


def markdown(summary: dict) -> str:
    def share(found: dict | None, key: str) -> str:
        return "no bar reached it" if not found or found[key] is None else f"{found[key]:.0%}"

    lines = ["# Which way of marking sentences works",
             "",
             f"Texts stitched from {summary['half_words']} words of a human document and "
             f"{summary['half_words']} words of an AI document, in both orders. Bars chosen on "
             f"{summary['texts']['calib']} texts from the calib half; figures below are for "
             f"{summary['texts']['test']} texts from the test half, of which "
             f"{summary['texts_shown_marks']['test']} score 35% or more and would show marks.",
             "",
             "| | Leave one out | Windows |",
             "|---|---|---|"]
    both = [summary["methods"][method] for method in METHODS]
    rows = [("Marked sentences that lie in the AI half", [share(m["test_weak"], "precision") for m in both]),
            ("AI-half sentences that get marked", [share(m["test_weak"], "recall") for m in both]),
            ("Strongly marked sentences in the AI half", [share(m["test_strong"], "precision") for m in both]),
            ("AI-half sentences strongly marked", [share(m["test_strong"], "recall") for m in both]),
            ("Human texts at 35% or more that get any mark",
             [f"{m['control_texts_marked']} of {m['control_texts_at_35']}" for m in both]),
            ("Model runs per text", [str(m["runs_per_text"]) for m in both]),
            ("Seconds per text on the Mac mini", [str(m["seconds_per_text"]) for m in both]),
            ("Bar for a mark, for a strong mark", [f"{m['weak']}, {m['strong']}" for m in both])]
    lines += [f"| {name} | {values[0]} | {values[1]} |" for name, values in rows]
    lines += ["",
              f"The bar for a mark is the lowest at which {summary['weak_precision']:.0%} of marked sentences "
              f"lay in the AI half on the calib texts; for a strong mark, {summary['strong_precision']:.0%}.",
              f"The control is {both[0]['control_texts']} human documents on their own at 500 words.",
              ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--cache", help="keep the measured values here (numbers only) and reuse them if present")
    args = parser.parse_args()
    config.load_env()
    measured = None
    if args.cache:
        try:
            with open(args.cache) as handle:
                measured = json.load(handle)
        except FileNotFoundError:
            pass
    if measured is None:
        from .hosted import load_classifier

        with open(config.RESULTS_DIR / "calibration.json") as handle:
            reference = json.load(handle)["classifier-mirrors"][str(config.LONG_MAX_WORDS)]
        measured = measure(load_classifier(), probability_curve([reference["human"]], reference["ai"]))
        if args.cache:
            with open(args.cache, "w") as handle:
                json.dump(measured, handle)
    summary = analyse(measured)
    (config.RESULTS_DIR / "marks.json").write_text(json.dumps(summary, indent=2) + "\n")
    (config.RESULTS_DIR / "marks.md").write_text(markdown(summary))
    print(markdown(summary))


if __name__ == "__main__":
    main()
