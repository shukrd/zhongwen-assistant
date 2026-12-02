"""Скоринг аудирования: формула, submit attempt, утечка ключей, 409."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app import db, listening, llm
from app.llm import parse_listening_story
from app.main import app


QUESTIONS = [
    {
        "prompt": "谁起床了？",
        "choices": ["我", "他", "她"],
        "answer_index": 0,
    },
    {
        "prompt": "天气怎么样？",
        "choices": ["不好", "很好", "一般"],
        "answer_index": 1,
    },
    {
        "prompt": "我去哪里？",
        "choices": ["商店", "医院", "学校"],
        "answer_index": 2,
    },
]


def test_compute_score_boundaries() -> None:
    assert (
        listening.compute_score(speed_used_slow=False, play_count=1, wrong_count=0)
        == 10
    )
    assert (
        listening.compute_score(speed_used_slow=True, play_count=1, wrong_count=0) == 9
    )
    assert (
        listening.compute_score(speed_used_slow=False, play_count=3, wrong_count=0) == 8
    )
    assert (
        listening.compute_score(speed_used_slow=False, play_count=10, wrong_count=0) == 8
    )
    assert (
        listening.compute_score(speed_used_slow=False, play_count=1, wrong_count=3) == 4
    )
    assert (
        listening.compute_score(speed_used_slow=True, play_count=3, wrong_count=3) == 1
    )
    assert (
        listening.compute_score(speed_used_slow=False, play_count=0, wrong_count=0) == 10
    )


def test_parse_listening_story_valid() -> None:
    payload = {
        "text": "早上我起床。我去学校。",
        "questions": QUESTIONS,
    }
    parsed = parse_listening_story(json.dumps(payload, ensure_ascii=False))
    assert parsed["text"].startswith("早上")
    assert len(parsed["questions"]) == 3
    assert parsed["questions"][0]["answer_index"] == 0


def test_parse_listening_story_rejects_bad_shape() -> None:
    with pytest.raises(RuntimeError):
        parse_listening_story("not json")
    with pytest.raises(RuntimeError):
        parse_listening_story(json.dumps({"text": "x", "questions": []}))
    bad = {
        "text": "故事",
        "questions": [
            {"prompt": "q", "choices": ["a", "b"], "answer_index": 0},
            QUESTIONS[1],
            QUESTIONS[2],
        ],
    }
    with pytest.raises(RuntimeError):
        parse_listening_story(json.dumps(bad))


def _seed_exercise() -> db.ListeningExercise:
    topic = listening.list_topics()[0]
    return db.create_listening_exercise(
        topic_id=topic["id"],
        topic_title=topic["title"],
        level="hsk1",
        text="早上我起床。今天天气很好。我去学校。",
        questions=QUESTIONS,
        audio=b"FAKE",
        exercise_id="ex-quiz-1",
    )


def test_get_hides_answer_keys_until_attempt(client: TestClient) -> None:
    exercise = _seed_exercise()
    got = client.get(f"/listening/{exercise.id}").json()
    assert got["attempt"] is None
    assert len(got["questions"]) == 3
    for q in got["questions"]:
        assert q.get("answer_index") is None


def test_submit_attempt_happy_path(client: TestClient) -> None:
    exercise = _seed_exercise()
    r = client.post(
        f"/listening/{exercise.id}/attempt",
        json={
            "speed_used_slow": True,
            "play_count": 3,
            "answers": [0, 0, 2],  # one wrong → −2; slow −1; replays −2 → 5
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["attempt"]["score"] == 5
    assert data["attempt"]["wrong_count"] == 1
    assert data["attempt"]["speed_used_slow"] is True
    assert data["attempt"]["play_count"] == 3
    assert data["attempt"]["answers"] == [0, 0, 2]
    for i, q in enumerate(data["questions"]):
        assert q["answer_index"] == QUESTIONS[i]["answer_index"]

    listed = client.get("/listening").json()["items"]
    item = next(i for i in listed if i["id"] == exercise.id)
    assert item["attempt"]["score"] == 5
    assert item["questions"][0]["answer_index"] == 0


def test_submit_attempt_perfect_score(client: TestClient) -> None:
    exercise = _seed_exercise()
    r = client.post(
        f"/listening/{exercise.id}/attempt",
        json={"speed_used_slow": False, "play_count": 1, "answers": [0, 1, 2]},
    )
    assert r.status_code == 200
    assert r.json()["attempt"]["score"] == 10
    assert r.json()["attempt"]["wrong_count"] == 0


def test_submit_attempt_conflict_409(client: TestClient) -> None:
    exercise = _seed_exercise()
    body = {"speed_used_slow": False, "play_count": 1, "answers": [0, 1, 2]}
    assert client.post(f"/listening/{exercise.id}/attempt", json=body).status_code == 200
    assert client.post(f"/listening/{exercise.id}/attempt", json=body).status_code == 409


def test_submit_attempt_no_questions_400(client: TestClient) -> None:
    topic = listening.list_topics()[0]
    exercise = db.create_listening_exercise(
        topic_id=topic["id"],
        topic_title=topic["title"],
        level="hsk1",
        text="没有问题。",
        questions=None,
        audio=b"x",
        exercise_id="ex-no-q",
    )
    r = client.post(
        f"/listening/{exercise.id}/attempt",
        json={"speed_used_slow": False, "play_count": 1, "answers": [0, 1, 2]},
    )
    assert r.status_code == 400


def test_submit_attempt_bad_answer_index_400(client: TestClient) -> None:
    exercise = _seed_exercise()
    r = client.post(
        f"/listening/{exercise.id}/attempt",
        json={"speed_used_slow": False, "play_count": 1, "answers": [0, 1, 5]},
    )
    assert r.status_code == 400


def test_build_listening_prompt_mentions_eight_sentences_and_json() -> None:
    prompt = llm.build_listening_story_prompt(level="hsk1", topic_title="吃东西")
    assert "8" in prompt
    assert "questions" in prompt
    assert "answer_index" in prompt
