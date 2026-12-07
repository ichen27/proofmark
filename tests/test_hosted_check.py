from detecteval import hosted_check


def test_sample_is_seeded_and_spread_over_the_lengths():
    items = [{"key": f"t{i}@{rung}", "rung": rung, "text": "x"} for rung in (75, 150, 300, 500) for i in range(30)]
    first = hosted_check.sample(items, 20, seed=3)
    assert first == hosted_check.sample(items, 20, seed=3)
    assert len(first) == 20
    assert {item["rung"] for item in first} == {75, 150, 300, 500}


def test_largest_difference():
    assert hosted_check.largest_difference([(1.0, 1.004), (2.0, 1.98), (-3.0, -3.0)]) == 0.02


def test_largest_difference_of_nothing_is_zero():
    assert hosted_check.largest_difference([]) == 0.0
