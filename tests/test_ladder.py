from detecteval import ladder


def test_counts_fall_in_the_right_range():
    rows = ladder.count([1, 14, 15, 99], [34, 35, 85, 85])
    assert [(row["human"], row["ai"]) for row in rows] == [(2, 0), (1, 1), (0, 1), (0, 0), (1, 2)]
    assert [(row["from"], row["to"]) for row in rows] == [(0, 15), (15, 35), (35, 60), (60, 85), (85, 100)]
    assert rows[4]["ai_in_100"] == 67


def test_an_empty_range_has_no_figure():
    assert ladder.count([1], [99])[2]["ai_in_100"] is None


def test_the_top_range_includes_100():
    assert ladder.count([], [100])[4]["ai"] == 1
