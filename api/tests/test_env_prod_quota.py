"""Дневной лимит генерации на проде (features/env.feature).

Контракт (api/app/env_quota.py):
- ZH_APP_ENV=production → не больше ZH_LISTENING_DAILY_LIMIT успешных POST /listening за сутки
  (по умолчанию 2); только успешное сохранение упражнения уменьшает остаток.
- Любое другое ZH_APP_ENV или отсутствие переменной → без лимита.
- ZH_QUOTA_TIMEZONE — IANA TZ для границы «суток» (не задана → UTC).
- Превышение лимита → 429 до вызова LLM/TTS.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import db, llm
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

TOPIC_IDS = ("morning", "food", "school", "friends", "weather")


@pytest.fixture
def listening_client(
    tmp_db,
    llm_env,
    tts_env,
    mock_llm,
    mock_tts_http,
    monkeypatch: pytest.MonkeyPatch,
):
    async def fake_story(*, level: str, topic_title: str) -> dict:
        mock_llm.append(
            {"kind": "listening_story", "level": level, "topic_title": topic_title}
        )
        return dict(STORY_PAYLOAD)

    monkeypatch.setattr(llm, "generate_listening_story", fake_story)
    with TestClient(app) as client:
        yield client


def _onboard(client: TestClient) -> None:
    r = client.post("/onboarding", json={"gender": "female"})
    assert r.status_code == 200


def _post_listening(client: TestClient, topic_id: str):
    return client.post("/listening", json={"topic_id": topic_id})


def _story_llm_calls(mock_llm: list[dict]) -> int:
    return sum(1 for entry in mock_llm if entry.get("kind") == "listening_story")


def _exercise_count() -> int:
    return len(db.get_listening_exercises())


def _seed_successful_exercise(*, created_at: str) -> None:
    """Успешная генерация в прошлом (для границы суток)."""
    db.complete_onboarding(gender="female", voice_id=pick_voice_id("female"))
    exercise = db.create_listening_exercise(
        topic_id="morning",
        topic_title="早上的生活",
        level="hsk1",
        text=STORY,
        audio=b"FAKE-MP3:seed",
        questions=QUESTIONS,
    )
    with db._connect() as conn:
        conn.execute(
            "UPDATE listening_exercises SET created_at = ? WHERE id = ?",
            (created_at, exercise.id),
        )
        conn.commit()


def test_local_allows_more_than_two_generations_per_day(
    listening_client: TestClient,
    local_app_env,
    mock_llm: list,
    mock_tts_http: list,
) -> None:
    _onboard(listening_client)
    counts_before = (_story_llm_calls(mock_llm), len(mock_tts_http))

    for topic_id in TOPIC_IDS[:4]:
        r = _post_listening(listening_client, topic_id)
        assert r.status_code == 200, r.text
        assert r.json()["text"] == STORY
        assert len(r.json()["questions"]) == 3

    assert _exercise_count() == 4
    assert _story_llm_calls(mock_llm) == counts_before[0] + 4
    assert len(mock_tts_http) == counts_before[1] + 4


def test_local_when_zh_app_env_unset_allows_more_than_two_generations(
    listening_client: TestClient,
    tmp_db,
    llm_env,
    tts_env,
    mock_llm,
    mock_tts_http,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ZH_APP_ENV", raising=False)
    monkeypatch.delenv("ZH_LISTENING_DAILY_LIMIT", raising=False)
    monkeypatch.delenv("ZH_QUOTA_TIMEZONE", raising=False)

    async def fake_story(*, level: str, topic_title: str) -> dict:
        mock_llm.append({"kind": "listening_story"})
        return dict(STORY_PAYLOAD)

    monkeypatch.setattr(llm, "generate_listening_story", fake_story)

    with TestClient(app) as client:
        _onboard(client)
        for topic_id in TOPIC_IDS[:3]:
            r = _post_listening(client, topic_id)
            assert r.status_code == 200, r.text


def test_production_allows_two_generations_then_returns_429(
    listening_client: TestClient,
    production_app_env,
) -> None:
    _onboard(listening_client)

    for topic_id in TOPIC_IDS[:2]:
        r = _post_listening(listening_client, topic_id)
        assert r.status_code == 200, r.text

    assert _exercise_count() == 2

    r = _post_listening(listening_client, TOPIC_IDS[2])
    assert r.status_code == 429, r.text
    assert _exercise_count() == 2


def test_production_quota_checked_before_llm_and_tts(
    listening_client: TestClient,
    production_app_env,
    mock_llm: list,
    mock_tts_http: list,
) -> None:
    _onboard(listening_client)

    for topic_id in TOPIC_IDS[:2]:
        assert _post_listening(listening_client, topic_id).status_code == 200

    llm_before = _story_llm_calls(mock_llm)
    tts_before = len(mock_tts_http)

    r = _post_listening(listening_client, TOPIC_IDS[2])
    assert r.status_code == 429, r.text
    assert _story_llm_calls(mock_llm) == llm_before
    assert len(mock_tts_http) == tts_before


def test_production_resets_after_previous_calendar_day(
    listening_client: TestClient,
    production_app_env,
    tmp_db,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ZH_QUOTA_TIMEZONE", "UTC")
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    _seed_successful_exercise(created_at=yesterday)
    _seed_successful_exercise(created_at=yesterday)
    assert _exercise_count() == 2

    _onboard(listening_client)
    r = _post_listening(listening_client, "morning")
    assert r.status_code == 200, r.text
    assert _exercise_count() == 3


def test_production_failed_llm_does_not_consume_daily_quota(
    listening_client: TestClient,
    production_app_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _onboard(listening_client)
    assert _post_listening(listening_client, TOPIC_IDS[0]).status_code == 200
    assert _exercise_count() == 1

    call_count = 0

    async def fail_once(*, level: str, topic_title: str) -> dict:
        nonlocal call_count
        call_count += 1
        raise RuntimeError("llm down")

    monkeypatch.setattr(llm, "generate_listening_story", fail_once)
    r = _post_listening(listening_client, TOPIC_IDS[1])
    assert r.status_code == 502
    assert _exercise_count() == 1

    async def fake_story(*, level: str, topic_title: str) -> dict:
        return dict(STORY_PAYLOAD)

    monkeypatch.setattr(llm, "generate_listening_story", fake_story)
    assert _post_listening(listening_client, TOPIC_IDS[1]).status_code == 200
    assert _exercise_count() == 2

    r = _post_listening(listening_client, TOPIC_IDS[2])
    assert r.status_code == 429, r.text
    assert _exercise_count() == 2


def test_production_daily_limit_from_env(
    listening_client: TestClient,
    production_app_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ZH_LISTENING_DAILY_LIMIT", "1")
    _onboard(listening_client)

    assert _post_listening(listening_client, TOPIC_IDS[0]).status_code == 200
    r = _post_listening(listening_client, TOPIC_IDS[1])
    assert r.status_code == 429, r.text
    assert _exercise_count() == 1