import logging
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from starlette.testclient import TestClient

from detecteval import hosted

JSON = {"content-type": "application/json"}


def prose(words: int, loaded_sentences: tuple[int, ...] = (), every: bool = False) -> str:
    """Ten-word sentences that start with a capital; the chosen ones (or all) carry the word LOADED."""
    out = []
    for number in range(words // 10):
        marker = "LOADED" if every or number in loaded_sentences else "plain"
        out.append(f"Sentence{number} " + " ".join(f"{marker}{i}" for i in range(8)) + " end.")
    return " ".join(out)


HUMAN_200 = prose(200)
LOADED_200 = prose(200, every=True)
ONE_LOADED_200 = prose(200, loaded_sentences=(7,))
LONG_1500 = prose(1500)
LOADED_3000 = prose(3000, every=True)


def fake(texts: list[str]) -> list[float]:
    return [8.0 if "LOADED" in text else -8.0 for text in texts]


@pytest.fixture
def client():
    with TestClient(hosted.create_app(scorer=fake)) as made:
        yield made


def test_scores_with_the_given_scorer_and_reports_coverage(client):
    body = client.post("/score", json={"text": HUMAN_200}).json()
    assert body["ok"] is True
    assert body["covered_words"] == 200
    assert body["scored_words"] == 150          # 200 words are scored at the 150-word length
    assert body["summary"]["ai_likelihood_percent"] < 35
    assert body["passages"][0]["marks"] == []
    assert body["seconds"] >= 0


def test_marks_only_when_asked(client):
    assert client.post("/score", json={"text": ONE_LOADED_200}).json()["passages"][0]["marks"] == []


def test_marks_name_the_sentences_that_carry_the_score(client):
    body = client.post("/score", json={"text": ONE_LOADED_200, "marks": True}).json()
    assert body["summary"]["ai_likelihood_percent"] >= 35
    made = body["passages"][0]["marks"]
    assert any(mark["sentence"].startswith("Sentence7 ") for mark in made)
    assert all(mark["strength"] in (1, 2) for mark in made)
    assert len(made) < 20


def test_with_marks_a_passage_comes_with_all_its_sentences_and_what_was_not_scored(client):
    body = client.post("/score", json={"text": ONE_LOADED_200, "marks": True}).json()
    passage = body["passages"][0]
    assert passage["scored_at_words"] == 150 and passage["words"] == 200
    scored = " ".join(entry["sentence"] for entry in passage["sentences"])
    assert len(scored.split(" ")) == 150
    assert scored + " " + passage["unscored"] == ONE_LOADED_200
    assert passage["marks"] == [entry for entry in passage["sentences"] if entry["strength"]]
    assert passage["marks_checked"] is True


def test_a_passage_not_checked_for_marks_says_so_and_still_gives_its_sentences(client):
    passage = client.post("/score", json={"text": HUMAN_200, "marks": True}).json()["passages"][0]
    assert passage["marks_checked"] is False
    assert len(passage["sentences"]) == 15 and all(entry["strength"] == 0 for entry in passage["sentences"])
    late = client.post("/score", json={"text": LOADED_3000, "marks": True}).json()["passages"][5]
    assert late["marks_checked"] is False and late["sentences"] and late["unscored"] == ""


def test_without_marks_the_answer_carries_none_of_the_text_back(client):
    passage = client.post("/score", json={"text": ONE_LOADED_200}).json()["passages"][0]
    assert "sentences" not in passage and "unscored" not in passage and "marks_checked" not in passage


def test_no_marks_under_35_percent(client):
    assert client.post("/score", json={"text": HUMAN_200, "marks": True}).json()["passages"][0]["marks"] == []


def test_passages_at_most_limits_the_work(client):
    body = client.post("/score", json={"text": LONG_1500, "passages_at_most": 1}).json()
    assert len(body["passages"]) == 1
    assert body["covered_words"] <= 500
    assert any("first 1 passage" in note for note in body["notes"])


def test_passages_at_most_must_be_1_to_12(client):
    assert client.post("/score", json={"text": HUMAN_200, "passages_at_most": 0}).status_code == 400
    assert client.post("/score", json={"text": HUMAN_200, "passages_at_most": 13}).status_code == 400


def test_marks_stop_after_four_passages(client):
    body = client.post("/score", json={"text": LOADED_3000, "marks": True}).json()
    assert len(body["passages"]) == 6
    assert all(passage["marks"] == [] for passage in body["passages"][4:])


def test_too_short_is_an_answer_not_an_error(client):
    response = client.post("/score", json={"text": "Too short."})
    assert response.status_code == 200
    assert response.json()["ok"] is False


def test_bad_requests_get_a_sentence(client):
    assert client.post("/score", content=b"{", headers=JSON).status_code == 400
    assert client.post("/score", json={"text": 5}).status_code == 400
    assert client.post("/score", json={"words": "x"}).status_code == 400
    assert client.post("/score", content=b"x", headers={"content-type": "text/plain"}).status_code == 415
    huge = b'{"text":"' + b"a " * 250_000 + b'"}'
    response = client.post("/score", content=huge, headers=JSON)
    assert response.status_code == 413
    assert response.json()["ok"] is False and response.json()["error"]


def test_starting_until_the_model_is_ready():
    app = hosted.create_app(load=lambda: threading.Event().wait())      # a load that never finishes
    with TestClient(app) as made:
        response = made.post("/score", json={"text": HUMAN_200})
        assert response.status_code == 503
        assert response.json()["starting"] is True
        assert made.get("/health").json() == {"ok": True, "ready": False}


def test_ready_once_the_model_has_loaded():
    with TestClient(hosted.create_app(load=lambda: fake)) as made:
        for _ in range(200):
            if made.get("/health").json()["ready"]:
                break
            threading.Event().wait(0.01)
        assert made.post("/score", json={"text": HUMAN_200}).json()["ok"] is True


def test_no_punctuation_scores_and_marks_nothing(client):
    body = client.post("/score", json={"text": "LOADED item " * 100, "marks": True}).json()
    assert body["ok"] is True
    assert body["passages"][0]["marks"] == []


def test_a_failure_is_logged_by_kind_and_never_with_the_text(caplog):
    def broken(texts):
        raise RuntimeError(f"could not read {texts[0]}")

    with caplog.at_level(logging.INFO), TestClient(hosted.create_app(scorer=broken)) as made:
        response = made.post("/score", json={"text": "SECRETWORD " + HUMAN_200})
    assert response.status_code == 500
    assert response.json() == {"ok": False, "error": "Could not score the text."}
    assert "RuntimeError" in caplog.text
    assert "SECRETWORD" not in caplog.text


def test_two_requests_at_once_both_answer_correctly(client):
    with ThreadPoolExecutor(2) as pool:
        loaded, human = pool.map(lambda text: client.post("/score", json={"text": text}).json(),
                                 [LOADED_200, HUMAN_200])
    assert loaded["summary"]["ai_likelihood_percent"] >= 35 > human["summary"]["ai_likelihood_percent"]


def test_only_score_and_health_exist(client):
    assert client.get("/").status_code == 404
    assert client.get("/score").status_code == 405


def test_a_model_that_cannot_load_is_reported_and_not_called_starting(caplog):
    def broken():
        raise FileNotFoundError("/data/models/mirrors/model.safetensors")

    with caplog.at_level(logging.ERROR), TestClient(hosted.create_app(load=broken)) as made:
        for _ in range(200):
            if made.get("/health").status_code == 500:
                break
            threading.Event().wait(0.01)
        health = made.get("/health")
        assert health.status_code == 500
        assert health.json() == {"ok": False, "ready": False, "error": "The model could not be loaded."}
        response = made.post("/score", json={"text": HUMAN_200})
        assert response.status_code == 500
        assert response.json() == {"ok": False, "error": "The model could not be loaded."}
    assert "FileNotFoundError" in caplog.text and "model.safetensors" in caplog.text


def test_in_batches_runs_texts_of_like_length_together_and_keeps_their_order():
    texts = ["a b c d e f", "a", "a b c d e", "a b", "a b c"]
    asked = []

    def score_batch(batch):
        asked.append(batch)
        return [float(len(text.split())) for text in batch]

    assert hosted.in_batches(texts, score_batch, size=2) == [6.0, 1.0, 5.0, 2.0, 3.0]
    assert asked == [["a", "a b"], ["a b c", "a b c d e"], ["a b c d e f"]]


def test_in_batches_of_nothing_asks_for_nothing():
    assert hosted.in_batches([], lambda batch: 1 / 0, size=8) == []
