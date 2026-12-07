from detecteval import marks_eval

VALUES = [5.0, 4.0, 3.0, 2.0, 1.0]
IN_AI = [True, True, False, True, False]


def test_rates_counts_marked_sentences_and_where_they_fall():
    assert marks_eval.rates(VALUES, IN_AI, 2.0) == {"marked": 4, "in_ai": 3, "precision": 0.75, "recall": 1.0}


def test_rates_with_nothing_marked_has_no_precision():
    assert marks_eval.rates(VALUES, IN_AI, 9.0) == {"marked": 0, "in_ai": 0, "precision": None, "recall": 0.0}


def test_choose_bar_takes_the_lowest_bar_that_keeps_the_precision():
    assert marks_eval.choose_bar(VALUES, IN_AI, 0.75) == 2.0
    assert marks_eval.choose_bar(VALUES, IN_AI, 0.8) == 4.0


def test_choose_bar_is_none_when_no_bar_reaches_the_precision():
    assert marks_eval.choose_bar([1.0, 2.0], [False, False], 0.8) is None


def test_stitch_labels_each_sentence_by_its_half():
    sentences, in_ai = marks_eval.stitch("Human one. Human two.", "Machine three.", ai_first=False)
    assert sentences == ["Human one.", "Human two.", "Machine three."]
    assert in_ai == [False, False, True]
    sentences, in_ai = marks_eval.stitch("Human one. Human two.", "Machine three.", ai_first=True)
    assert sentences == ["Machine three.", "Human one.", "Human two."]
    assert in_ai == [True, False, False]


def test_pairs_are_seeded_and_capped():
    humans, machines = [f"h{i}" for i in range(10)], [f"a{i}" for i in range(7)]
    made = marks_eval.pairs(humans, machines, at_most=5, seed=1)
    assert made == marks_eval.pairs(humans, machines, at_most=5, seed=1)
    assert len(made) == 5 and len({human for human, _ in made}) == 5
