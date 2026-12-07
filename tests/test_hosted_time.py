from detecteval import hosted_time


def test_one_text_of_each_length_is_the_first_by_key():
    items = [{"key": "b", "rung": 75}, {"key": "a", "rung": 75}, {"key": "c", "rung": 500}, {"key": "d", "rung": 300}]
    chosen = hosted_time.one_of_each(items, (75, 300, 500))
    assert [(rung, item["key"]) for rung, item in chosen.items()] == [(75, "a"), (300, "d"), (500, "c")]


def test_a_missing_length_is_an_error():
    try:
        hosted_time.one_of_each([{"key": "a", "rung": 75}], (75, 300))
    except ValueError as error:
        assert "300" in str(error)
    else:
        raise AssertionError("expected a ValueError")


def test_long_text_is_cut_to_the_words_asked_for():
    items = [{"key": "a", "rung": 500, "text": "one two three"}, {"key": "b", "rung": 500, "text": "four five"}]
    assert hosted_time.long_text(items, 4) == "one two three four"
