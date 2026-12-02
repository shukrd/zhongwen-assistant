"""POST /listening: LLM story+quiz → TTS → persist (LLM/TTS mocked)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from httpx import HTTPError

from app import db, llm, tts
from app.main import app
from app.onboarding import pick_voice_id


STORY = (
    "早上我起床。我洗脸刷牙。然后我吃早饭。"
    "我出门上学。今天天气很好。我很高兴。"
    "路上我见到朋友。我们一起去学校。"
)

QUESTIONS = [
    {
        "prompt": "我早上做什么？",
        "choices": ["起床", "睡觉", "旅行"],
        "answer_index": 0,
    },
    {
        "prompt": "今天天气怎么样？",
        "choices": ["很冷", "很好", "下雨"],
        "answer_index": 1,
    },
    {
        "prompt": "我和谁一起去学校？",
        "choices": ["家人", "老师", "朋友"],
        "answer_index": 2,
    },
]

STORY_PAYLOAD = {"text": STORY, "questions": QUESTIONS}


@pytest.fixture
def listening_client(
    tmp_db, llm_env, tts_env, mock_llm, mock_tts_http, monkeypatch: pytest.MonkeyPatch
):
    async def fake_story(*, level: str, topic_title: str) -> dict:
        mock_llm.append(
            {"kind": "listening_story", "level": level, "topic_title": topic_title}
        )
        return dict(STORY_PAYLOAD)

    monkeypatch.setattr(llm, "generate_listening_story", fake_story)
    with TestClient(app) as c:
        yield c


def _onboard(client: TestClient) -> None:
    r = client.post("/onboarding", json={"gender": "female"})
    assert r.status_code == 200


def test_post_listening_happy_path(
    listening_client: TestClient, mock_tts_http: list
) -> None:
    _onboard(listening_client)
    r = listening_client.post("/listening", json={"topic_id": "morning"})
    assert r.status_code == 200
    data = r.json()
    assert data["topic_id"] == "morning"
    assert data["topic_title"] == "早上的生活"
    assert data["text"] == STORY
    assert data["level"] == "hsk1"
    assert data["id"]
    assert data["attempt"] is None
    assert len(data["questions"]) == 3
    for q in data["questions"]:
        assert "prompt" in q
        assert len(q["choices"]) == 3
        assert "answer_index" not in q or q["answer_index"] is None

    audio = listening_client.get(f"/listening/{data['id']}/audio")
    assert audio.status_code == 200
    assert audio.content.startswith(b"FAKE-MP3:")
    assert mock_tts_http
    assert mock_tts_http[-1]["json"]["input"] == STORY

    listed = listening_client.get("/listening").json()["items"]
    assert any(i["id"] == data["id"] for i in listed)
    listed_item = next(i for i in listed if i["id"] == data["id"])
    for q in listed_item["questions"]:
        assert q.get("answer_index") is None


def test_post_listening_unknown_topic_400(listening_client: TestClient) -> None:
    _onboard(listening_client)
    r = listening_client.post("/listening", json={"topic_id": "no-such"})
    assert r.status_code == 400


def test_post_listening_empty_topic_400(listening_client: TestClient) -> None:
    _onboard(listening_client)
    r = listening_client.post("/listening", json={"topic_id": "  "})
    assert r.status_code == 400


def test_post_listening_without_onboarding_400(listening_client: TestClient) -> None:
    r = listening_client.post("/listening", json={"topic_id": "food"})
    assert r.status_code == 400


def test_post_listening_llm_not_configured_503(
    tmp_db, tts_env, mock_tts_http, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(key, raising=False)
    db.complete_onboarding(
        gender="female",
        voice_id=pick_voice_id("female"),
    )
    with TestClient(app) as client:
        r = client.post("/listening", json={"topic_id": "food"})
        assert r.status_code == 503


def test_post_listening_tts_not_configured_503(
    listening_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _onboard(listening_client)
    for key in ("TTS_API_KEY", "TTS_BASE_URL", "TTS_MODEL"):
        monkeypatch.delenv(key, raising=False)
    r = listening_client.post("/listening", json={"topic_id": "food"})
    assert r.status_code == 503


def test_post_listening_llm_failure_502(
    listening_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _onboard(listening_client)

    async def boom(*, level: str, topic_title: str) -> dict:
        raise RuntimeError("llm down")

    monkeypatch.setattr(llm, "generate_listening_story", boom)
    r = listening_client.post("/listening", json={"topic_id": "food"})
    assert r.status_code == 502


def test_post_listening_tts_failure_502(
    listening_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _onboard(listening_client)

    async def boom(
        *, text: str, voice_id: str | None = None, voice: str | None = None
    ):
        raise HTTPError("tts down")

    monkeypatch.setattr(tts, "synthesize", boom)
    r = listening_client.post("/listening", json={"topic_id": "food"})
    assert r.status_code == 502
