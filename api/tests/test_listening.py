"""API аудирования: темы, список, получение, аудио (без LLM/TTS)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app import db, listening


def test_topics_returns_catalog(client: TestClient) -> None:
    r = client.get("/listening/topics")
    assert r.status_code == 200
    data = r.json()
    assert len(data["topics"]) >= 1
    assert data["topics"][0]["id"]
    assert data["topics"][0]["title"]
    assert data["topics"] == listening.list_topics()


def test_list_get_audio_happy_path(client: TestClient) -> None:
    topic = listening.list_topics()[0]
    exercise = db.create_listening_exercise(
        topic_id=topic["id"],
        topic_title=topic["title"],
        level="hsk1",
        text="今天天气很好。我去公园。",
        audio=b"FAKE-MP3-BYTES",
        exercise_id="ex-fixed-1",
    )

    listed = client.get("/listening")
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == exercise.id
    assert items[0]["text"] == exercise.text
    assert items[0]["topic_id"] == topic["id"]

    got = client.get(f"/listening/{exercise.id}")
    assert got.status_code == 200
    assert got.json()["id"] == exercise.id
    assert got.json()["topic_title"] == topic["title"]

    audio = client.get(f"/listening/{exercise.id}/audio")
    assert audio.status_code == 200
    assert audio.headers["content-type"].startswith("audio/mpeg")
    assert audio.content == b"FAKE-MP3-BYTES"


def test_get_and_audio_404(client: TestClient) -> None:
    assert client.get("/listening/missing-id").status_code == 404
    assert client.get("/listening/missing-id/audio").status_code == 404


def test_audio_404_when_file_missing(client: TestClient) -> None:
    topic = listening.list_topics()[0]
    exercise = db.create_listening_exercise(
        topic_id=topic["id"],
        topic_title=topic["title"],
        level="hsk2",
        text="我喜欢喝茶。",
        audio=b"x",
        exercise_id="ex-no-file",
    )
    db.listening_audio_path(exercise.id).unlink()
    r = client.get(f"/listening/{exercise.id}/audio")
    assert r.status_code == 404


def test_list_newest_first(client: TestClient, monkeypatch) -> None:
    topic = listening.list_topics()[0]
    times = iter(["2026-01-01T00:00:00+00:00", "2026-01-02T00:00:00+00:00"])
    monkeypatch.setattr(db, "_now", lambda: next(times))
    first = db.create_listening_exercise(
        topic_id=topic["id"],
        topic_title=topic["title"],
        level="hsk1",
        text="第一",
        audio=b"a",
        exercise_id="ex-old",
    )
    second = db.create_listening_exercise(
        topic_id=topic["id"],
        topic_title=topic["title"],
        level="hsk1",
        text="第二",
        audio=b"b",
        exercise_id="ex-new",
    )
    items = client.get("/listening").json()["items"]
    assert [i["id"] for i in items] == [second.id, first.id]
