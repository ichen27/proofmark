"""How often a text in each score range was AI-written, on texts held out from the curve.

    python -m detecteval.ladder

An app that shows the AI likelihood with a plain statement ("reads as human-written" up to "reads as
AI-written") needs a measured figure behind each statement. This fits the score-to-likelihood curve on the
calib half of the long set, gives every test-half text its percentage, and counts human and AI texts in
each range. Texts of 150, 300 and 500 words are counted together; 75-word texts are left out because a
result that short is shown as unreliable.

Writes results/ladder.json. With a private human reference on this machine it also counts with that
reference in the curve, as the local detector does. Counts only: nothing about any private document.
"""
from __future__ import annotations

import json

from . import calibration, compare, config
from .calibration import likelihood, probability_curve

DETECTOR = "classifier-mirrors"
RANGES = [(0, 15), (15, 35), (35, 60), (60, 85), (85, 100)]
RUNGS = [150, 300, 500]


def count(percents_human: list[int], percents_ai: list[int]) -> list[dict]:
    """Human and AI texts per range, and how many in 100 were AI. The last range includes 100."""
    rows = []
    for low, high in RANGES:
        def inside(percent: int, low=low, high=high) -> bool:
            return low <= percent < high or (high == 100 and percent == 100)

        human, ai = sum(map(inside, percents_human)), sum(map(inside, percents_ai))
        rows.append({"from": low, "to": high, "human": human, "ai": ai,
                     "ai_in_100": round(100 * ai / (human + ai)) if human + ai else None})
    return rows


def held_out_percents(private: dict | None) -> tuple[list[int], list[int]]:
    """Percentages of the test half's human and AI texts, from curves fitted on the calib half."""
    texts, scores = compare.load_texts(), compare.load_scores()[DETECTOR]
    percents: dict[str, list[int]] = {"human": [], "ai": []}
    for rung in RUNGS:
        keys = [key for key in compare.keys_of(texts, "long", rung) if key in scores]
        fit = {label: sorted(scores[key] for key in keys
                             if texts[key]["split"] == "calib" and texts[key]["label"] == label)
               for label in percents}
        humans = [fit["human"]] + ([private[str(rung)]["human"]] if private else [])
        curve = probability_curve(humans, fit["ai"])
        for key in keys:
            if texts[key]["split"] == "test" and texts[key]["label"] in percents:
                percents[texts[key]["label"]].append(round(100 * likelihood(curve, scores[key])))
    return percents["human"], percents["ai"]


def main() -> None:
    config.load_env()
    human, ai = held_out_percents(None)
    out = {"detector": DETECTOR, "rungs": RUNGS, "texts": len(human) + len(ai), "public": count(human, ai),
           "with_private": None}
    if calibration.private_path().exists():
        with open(calibration.private_path()) as handle:
            out["with_private"] = count(*held_out_percents(json.load(handle)[DETECTOR]))
    (config.RESULTS_DIR / "ladder.json").write_text(json.dumps(out, indent=2) + "\n")
    for name in ("public", "with_private"):
        if out[name]:
            print(name, [row["ai_in_100"] for row in out[name]], "of", out["texts"], "texts")


if __name__ == "__main__":
    main()
