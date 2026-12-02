"""Onboarding, profile, TTS (LLM mocked)."""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app


def test_health(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_me_needs_onboarding(client: TestClient) -> None:
    r = client.get("/me")
    assert r.status_code == 200
    data = r.json()
    assert data["needs_onboarding"] is True
    assert "assistant" not in data
    assert "active_session" not in data
    assert data["user"]["id"] == "default"
    assert data["user"]["level"] == "hsk1"
    assert data["user"]["gender"] is None
    assert data["user"]["voice_id"] is None


def test_onboarding_sets_voice_without_llm(tmp_db) -> None:
    with TestClient(app) as client:
        r = client.post("/onboarding", json={"gender": "female"})
        assert r.status_code == 200
        data = r.json()
        assert data["created"] is True
        assert data["user"]["gender"] == "female"
        assert data["user"]["voice_id"] == "zh-CN-female-1"
        assert "assistant" not in data
        assert "greeting" not in data

        me = client.get("/me").json()
        assert me["needs_onboarding"] is False
        assert me["user"]["voice_id"] == "zh-CN-female-1"


def test_onboarding_idempotent_keeps_gender(client: TestClient) -> None:
    first = client.post("/onboarding", json={"gender": "male"}).json()
    assert first["created"] is True
    assert first["user"]["gender"] == "male"

    second = client.post("/onboarding", json={"gender": "female"}).json()
    assert second["created"] is False
    assert second["user"]["gender"] == "male"
    assert second["user"]["voice_id"] == "zh-CN-male-1"


def test_onboarding_without_llm_config_succeeds(
    tmp_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(key, raising=False)
    with TestClient(app) as client:
        r = client.post("/onboarding", json={"gender": "female"})
    assert r.status_code == 200
    assert r.json()["created"] is True


def test_patch_me_updates_level(client: TestClient) -> None:
    client.post("/onboarding", json={"gender": "female"})
    assert client.get("/me").json()["user"]["level"] == "hsk1"

    patched = client.patch("/me", json={"level": "hsk2"})
    assert patched.status_code == 200
    assert patched.json()["user"]["level"] == "hsk2"
    assert client.get("/me").json()["user"]["level"] == "hsk2"


def test_patch_me_rejects_invalid_level(client: TestClient) -> None:
    r = client.patch("/me", json={"level": "hsk9"})
    assert r.status_code == 422


def test_removed_chat_and_stt_routes(client: TestClient) -> None:
    assert client.post("/chat", json={"session_id": "x", "message": "你好"}).status_code == 404
    assert client.post("/sessions", json={}).status_code == 404
    assert client.post("/stt").status_code == 404


def test_migrates_voice_from_legacy_assistant(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "app.db")
    conn = sqlite3.connect(tmp_path / "app.db")
    conn.executescript(
        """
        CREATE TABLE users (
            id TEXT PRIMARY KEY,
            display_name TEXT,
            level TEXT NOT NULL DEFAULT 'hsk1',
            notes TEXT NOT NULL DEFAULT '[]',
            interests TEXT NOT NULL DEFAULT '[]'
        );
        INSERT INTO users (id, level, notes, interests)
        VALUES ('default', 'hsk1', '[]', '[]');
        CREATE TABLE assistants (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            gender TEXT NOT NULL,
            name TEXT NOT NULL,
            voice_id TEXT NOT NULL,
            self_facts TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        );
        INSERT INTO assistants (id, gender, name, voice_id, self_facts, created_at)
        VALUES (1, 'male', '小明', 'zh-CN-male-1', '[]', '2020-01-01T00:00:00+00:00');
        """
    )
    conn.commit()
    conn.close()

    user = db.get_user()
    assert user.gender == "male"
    assert user.voice_id == "zh-CN-male-1"
    with TestClient(app) as client:
        me = client.get("/me").json()
    assert me["needs_onboarding"] is False
    assert me["user"]["gender"] == "male"


def test_tts_returns_audio(
    client: TestClient, tts_env, mock_tts_http: list
) -> None:
    client.post("/onboarding", json={"gender": "female"})
    r = client.post("/tts", json={"text": "你好"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("audio/")
    assert r.content.startswith(b"FAKE-MP3:")
    assert r.headers.get("x-voice-id") == "zh-CN-female-1"
    assert r.headers.get("x-provider-voice") == "nova"
    assert mock_tts_http
    assert mock_tts_http[-1]["json"]["voice"] == "nova"
    assert mock_tts_http[-1]["json"]["input"] == "你好"
    assert mock_tts_http[-1]["url"].endswith("/audio/speech")


def test_tts_maps_female_and_male_voices(
    client: TestClient, tts_env, mock_tts_http: list
) -> None:
    client.post("/onboarding", json={"gender": "female"})
    female = client.post(
        "/tts", json={"text": "你好", "voice_id": "zh-CN-female-1"}
    )
    assert female.status_code == 200
    assert female.headers.get("x-provider-voice") == "nova"
    female_audio = female.content

    male = client.post(
        "/tts", json={"text": "你好", "voice_id": "zh-CN-male-1"}
    )
    assert male.status_code == 200
    assert male.headers.get("x-provider-voice") == "onyx"
    assert male.content != female_audio
    assert male.content == b"FAKE-MP3:onyx"


def test_tts_empty_text_returns_400(
    client: TestClient, tts_env, mock_tts_http: list
) -> None:
    client.post("/onboarding", json={"gender": "female"})
    r = client.post("/tts", json={"text": "   "})
    assert r.status_code == 400
    assert mock_tts_http == []


def test_tts_without_config_returns_503(
    tmp_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in ("TTS_API_KEY", "TTS_BASE_URL", "TTS_MODEL"):
        monkeypatch.delenv(key, raising=False)
    with TestClient(app) as client:
        client.post("/onboarding", json={"gender": "female"})
        r = client.post("/tts", json={"text": "你好"})
    assert r.status_code == 503


def test_cors_preflight(client: TestClient) -> None:
    r = client.options(
        "/onboarding",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert r.status_code == 200
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
