"""Which sentences of a passage to mark as reading AI-written.

The classifier judges a passage as a whole, so a sentence has no score of its own. Two ways of getting
one are kept here, and ``marks_eval`` measures both on texts stitched from human and AI halves:

  leave_one_out   score the passage again with each group of sentences removed; a sentence's value is how
                  far the score falls without its group
  windows         score the run of about 75 words around each sentence

``windows`` is the one in use (results/marks.md): at the same share of marks in the AI half it marked 93%
of the AI-half sentences where ``leave_one_out`` marked 30%. So a mark says that the stretch of about 75
words around the sentence reads as AI-written on its own. It cannot single out one sentence inside a
stretch, and a human text the classifier gets wrong is marked like any other.

Everything here works on a passage as the detectors see it (whitespace already collapsed) and takes the
scoring function as an argument, so it needs no model and no PyTorch. Scores are the classifier's log-odds:
higher is more AI-like.
"""
from __future__ import annotations

import re
from collections.abc import Callable

Scorer = Callable[[list[str]], list[float]]

METHOD = "windows"      # chosen by measurement, as are the two bars: results/marks.json
WEAK = 1.33             # a sentence at or above this value is marked
STRONG = 7.77           # and at or above this one, marked strongly
MIN_SENTENCES = 3       # a shorter passage is too little to tell sentences apart
MAX_WINDOWS = 48        # model runs one passage may cost for its marks; the measured texts had up to 47 sentences

_END = re.compile(r"[.!?][\"'”’)\]]*$")
_OPENS = re.compile(r"[\"'“‘(\[]*[A-Z0-9]")
_ABBREVIATIONS = {"dr", "mr", "mrs", "ms", "st", "vs", "etc", "e.g", "i.e"}


def _ends_sentence(word: str, following: str) -> bool:
    if not _END.search(word) or not _OPENS.match(following):
        return False
    bare = word.rstrip("\"'”’)]")
    if bare.endswith("."):
        stem = bare[:-1].lstrip("\"'“‘([")
        if stem.lower() in _ABBREVIATIONS or (len(stem) == 1 and stem.isupper()):
            return False
    return True


def split_sentences(text: str) -> list[str]:
    """Sentences in order; joining them with single spaces gives the text back."""
    words = text.split(" ")
    sentences, start = [], 0
    for position in range(len(words) - 1):
        if _ends_sentence(words[position], words[position + 1]):
            sentences.append(" ".join(words[start:position + 1]))
            start = position + 1
    sentences.append(" ".join(words[start:]))
    return sentences


def groups(sentences: list[str], at_most: int = 8) -> list[list[int]]:
    """Consecutive sentence indices in at most ``at_most`` groups of near-equal word count."""
    if at_most < 1:
        raise ValueError("at_most must be at least 1")
    counts = [len(sentence.split(" ")) for sentence in sentences]
    total, wanted = sum(counts), min(at_most, len(sentences))
    buckets: list[list[int]] = [[] for _ in range(wanted)]
    before = 0
    for index, count in enumerate(counts):
        middle = before + count / 2
        buckets[min(wanted - 1, int(middle * wanted / total))].append(index)
        before += count
    return [bucket for bucket in buckets if bucket]


def leave_one_out(sentences: list[str], score: Scorer, at_most: int = 8) -> list[float]:
    """Per sentence, the passage's score minus its score with that sentence's group removed."""
    made = groups(sentences, at_most)
    texts = [" ".join(sentences)]
    for group in made:
        texts.append(" ".join(sentence for index, sentence in enumerate(sentences) if index not in group))
    whole, *without = score(texts)
    values = [0.0] * len(sentences)
    for group, remaining in zip(made, without, strict=True):
        for index in group:
            values[index] = whole - remaining
    return values


def windows(sentences: list[str], score: Scorer, words: int = 75, at_most: int = MAX_WINDOWS) -> list[float]:
    """Per sentence, the score of the run of sentences around it that first reaches ``words`` words.

    At most ``at_most`` runs are scored, however many sentences there are: a text of very short sentences
    must not cost a model run each. Past that number only evenly spaced sentences get a run of their own
    and each of the others takes the value of the nearest one that did. A run shared by several sentences
    is scored once.
    """
    if at_most < 2:
        raise ValueError("at_most must be at least 2")
    counts = [len(sentence.split(" ")) for sentence in sentences]
    total = len(sentences)
    scored = (list(range(total)) if total <= at_most
              else sorted({round(step * (total - 1) / (at_most - 1)) for step in range(at_most)}))
    spans = []
    for index in scored:
        first = last = index
        size = counts[index]
        while size < words and (first > 0 or last < total - 1):
            if last < total - 1 and (first == 0 or last - index <= index - first):
                last += 1
                size += counts[last]
            else:
                first -= 1
                size += counts[first]
        spans.append((first, last))
    distinct = list(dict.fromkeys(spans))
    value = dict(zip(distinct, score([" ".join(sentences[first:last + 1]) for first, last in distinct]),
                     strict=True))
    values, nearest = [], 0
    for index in range(total):
        while nearest + 1 < len(scored) and abs(scored[nearest + 1] - index) <= abs(scored[nearest] - index):
            nearest += 1
        values.append(value[spans[nearest]])
    return values


def strengths(values: list[float], weak: float, strong: float) -> list[int]:
    """0 for an unmarked sentence, 1 for a marked one, 2 for a strongly marked one."""
    return [2 if value >= strong else 1 if value >= weak else 0 for value in values]


def rate_passage(text: str, score: Scorer | None) -> list[dict]:
    """Every sentence of one passage, in order, as {"sentence", "strength"} with strength 0, 1 or 2.

    With no ``score`` nothing is run and every strength is 0: the sentences of a passage that is not
    being checked for marks."""
    sentences = split_sentences(text)
    if score is None or len(sentences) < MIN_SENTENCES:
        found = [0] * len(sentences)
    else:
        values = leave_one_out(sentences, score) if METHOD == "leave_one_out" else windows(sentences, score)
        found = strengths(values, WEAK, STRONG)
    return [{"sentence": sentence, "strength": strength}
            for sentence, strength in zip(sentences, found, strict=True)]


def mark_passage(text: str, score: Scorer) -> list[dict]:
    """The marked sentences of one passage, in order, as {"sentence", "strength"}."""
    return [entry for entry in rate_passage(text, score) if entry["strength"]]
