import json

from detecteval import config, marks


def test_split_keeps_every_word():
    text = 'Dr. Lee paid $3.50 for it. "Why?" she asked. No reason given'
    parts = marks.split_sentences(text)
    assert " ".join(parts) == text
    assert len(parts) == 3


def test_no_sentence_end_is_one_sentence():
    assert marks.split_sentences("milk eggs flour butter") == ["milk eggs flour butter"]


def test_groups_cover_every_sentence_once_in_order():
    made = marks.groups(["a b c"] * 20, at_most=8)
    assert len(made) <= 8
    assert [i for group in made for i in group] == list(range(20))


def test_leave_one_out_finds_the_sentence_that_carries_the_score():
    sentences = ["plain one.", "LOADED two.", "plain three."]

    def score(texts):
        return [5.0 if "LOADED" in text else 1.0 for text in texts]

    assert marks.leave_one_out(sentences, score) == [0.0, 4.0, 0.0]


def test_windows_scores_each_sentence_in_context():
    sentences = ["w " * 40 + "end.", "LOADED " * 40 + "end.", "w " * 40 + "end."]

    def score(texts):
        return [float(text.count("LOADED")) for text in texts]

    values = marks.windows(sentences, score, words=75)
    assert len(values) == 3
    assert values[1] == max(values)


def test_windows_never_asks_for_more_than_a_set_number_of_runs():
    sentences = [f"Word{number}." for number in range(400)]
    asked = []

    def score(texts):
        asked.append(len(texts))
        return [float(text.count("Word399.")) for text in texts]

    values = marks.windows(sentences, score, words=75)
    assert len(values) == 400
    assert sum(asked) <= marks.MAX_WINDOWS
    assert values[0] == 0.0 and values[399] == 1.0


def test_windows_scores_a_shared_run_once():
    sentences = ["One two three.", "Four five six.", "Seven eight nine."]
    asked = []

    def score(texts):
        asked.extend(texts)
        return [1.0] * len(texts)

    assert marks.windows(sentences, score, words=75) == [1.0, 1.0, 1.0]
    assert asked == ["One two three. Four five six. Seven eight nine."]


def test_strengths_uses_both_bars():
    assert marks.strengths([0.1, 1.0, 3.0], weak=0.5, strong=2.0) == [0, 1, 2]


def test_mark_passage_skips_short_passages():
    assert marks.mark_passage("One. Two.", lambda texts: [9.0] * len(texts)) == []


def test_mark_passage_marks_the_sentences_whose_surroundings_score_high():
    sentences = [f"Sentence{number} " + "plain " * 23 + "end." for number in range(8)]
    sentences.append("Sentence8 " + "LOADED " * 23 + "end.")

    def score(texts):
        return [9.0 if "LOADED" in text else -9.0 for text in texts]

    made = marks.mark_passage(" ".join(sentences), score)
    assert made == [{"sentence": sentences[7], "strength": 2}, {"sentence": sentences[8], "strength": 2}]


def test_rate_passage_gives_every_sentence_in_order_with_its_strength():
    sentences = [f"Sentence{number} " + "plain " * 23 + "end." for number in range(8)]
    sentences.append("Sentence8 " + "LOADED " * 23 + "end.")

    def score(texts):
        return [9.0 if "LOADED" in text else -9.0 for text in texts]

    made = marks.rate_passage(" ".join(sentences), score)
    assert [entry["sentence"] for entry in made] == sentences
    assert [entry["strength"] for entry in made] == [0] * 7 + [2, 2]


def test_rate_passage_without_a_scorer_marks_nothing_and_runs_nothing():
    assert marks.rate_passage("One here. Two here. Three here.", None) == [
        {"sentence": "One here.", "strength": 0}, {"sentence": "Two here.", "strength": 0},
        {"sentence": "Three here.", "strength": 0}]


def test_rate_passage_of_a_short_passage_marks_nothing():
    made = marks.rate_passage("One. Two.", lambda texts: [9.0] * len(texts))
    assert made == [{"sentence": "One.", "strength": 0}, {"sentence": "Two.", "strength": 0}]


def test_chosen_method_is_one_of_the_two():
    assert marks.METHOD in ("leave_one_out", "windows")
    assert 0 < marks.WEAK < marks.STRONG


def test_the_method_and_bars_are_the_measured_ones():
    measured = json.loads((config.RESULTS_DIR / "marks.json").read_text())["methods"]
    best = max(measured, key=lambda method: measured[method]["test_weak"]["recall"])
    assert marks.METHOD == best
    assert marks.WEAK == round(measured[best]["weak"], 2)
    assert marks.STRONG == round(measured[best]["strong"], 2)
