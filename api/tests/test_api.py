"""Stage-1 API: onboarding, profiles, chat (LLM mocked)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import db, llm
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
    assert data["assistant"] is None
    assert data["user"]["id"] == "default"
    assert data["user"]["level"] == "hsk1"


def test_onboarding_creates_assistant_and_greeting(
    client: TestClient, mock_llm: list
) -> None:
    r = client.post("/onboarding", json={"gender": "female"})
    assert r.status_code == 200
    data = r.json()
    assert data["created"] is True
    assert data["assistant"]["gender"] == "female"
    assert data["assistant"]["name"]
    assert data["assistant"]["voice_id"] == "zh-CN-female-1"
    assert data["greeting"]
    assert "你好" in data["greeting"] or data["assistant"]["name"] in data["greeting"]
    assert mock_llm  # greeting went through LLM

    me = client.get("/me").json()
    assert me["needs_onboarding"] is False
    assert me["assistant"]["name"] == data["assistant"]["name"]


def test_onboarding_idempotent_keeps_name(client: TestClient) -> None:
    first = client.post("/onboarding", json={"gender": "male"}).json()
    assert first["created"] is True
    name = first["assistant"]["name"]

    second = client.post("/onboarding", json={"gender": "female"}).json()
    assert second["created"] is False
    assert second["greeting"] is None
    assert second["assistant"]["name"] == name
    assert second["assistant"]["gender"] == "male"


def test_onboarding_without_llm_config_returns_503(
    tmp_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(key, raising=False)
    with TestClient(app) as client:
        r = client.post("/onboarding", json={"gender": "female"})
    assert r.status_code == 503
    assert db.get_assistant() is None


def test_chat_requires_onboarding(client: TestClient) -> None:
    r = client.post("/chat", json={"message": "你好"})
    assert r.status_code == 400


def test_chat_returns_llm_reply(client: TestClient, mock_llm: list) -> None:
    client.post("/onboarding", json={"gender": "female"})
    mock_llm.clear()

    r = client.post(
        "/chat",
        json={
            "message": "你好",
            "history": [{"role": "assistant", "content": "你好！我是小美。"}],
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["reply"]
    assert data["level"] == "hsk1"
    assert "stub" not in data
    assert mock_llm
    assert mock_llm[-1]["messages"][-1] == {"role": "user", "content": "你好"}


def test_chat_without_llm_config_returns_503(
    tmp_db, llm_env, mock_llm, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(app) as client:
        client.post("/onboarding", json={"gender": "female"})

        async def failing_chat(**_kwargs: object) -> str:
            raise llm.LlmNotConfiguredError("LLM is not configured")

        monkeypatch.setattr(llm, "chat_completion", failing_chat)
        r = client.post("/chat", json={"message": "你好"})
    assert r.status_code == 503


def test_stt_stub(client: TestClient) -> None:
    r = client.post(
        "/stt",
        files={"audio": ("clip.webm", b"fake", "audio/webm")},
    )
    assert r.status_code == 200
    assert r.json()["stub"] is True


def test_tts_stub(client: TestClient) -> None:
    r = client.post("/tts", json={"text": "你好", "voice": "zh-CN"})
    assert r.status_code == 200
    body = r.json()
    assert body["stub"] is True
    assert body["audio_url"] is None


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
