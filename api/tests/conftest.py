"""Shared fixtures: temp SQLite + mocked LLM/TTS (no network)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app import db, llm
from app.main import app


@pytest.fixture
def tmp_db(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(db, "DATA_DIR", tmp_path)
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "app.db")


@pytest.fixture
def llm_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.test/v1")
    monkeypatch.setenv("LLM_MODEL", "test-model")


@pytest.fixture
def tts_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TTS_API_KEY", "tts-test-key")
    monkeypatch.setenv("TTS_BASE_URL", "https://tts.test/v1")
    monkeypatch.setenv("TTS_MODEL", "tts-1")
    monkeypatch.delenv("TTS_PROVIDER", raising=False)
    monkeypatch.delenv("TTS_VOICE_MAP", raising=False)


@pytest.fixture
def mock_llm(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Replace chat_completion; records calls."""
    calls: list[dict] = []

    async def fake_chat_completion(
        *,
        system: str,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
    ) -> str:
        calls.append(
            {"system": system, "messages": messages, "temperature": temperature}
        )
        return "你好！今天天气很好。"

    monkeypatch.setattr(llm, "chat_completion", fake_chat_completion)
    return calls


@pytest.fixture
def mock_tts_http(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Mock httpx inside tts.synthesize; records requests, returns fake MP3 bytes."""
    calls: list[dict[str, Any]] = []

    class FakeResponse:
        def __init__(self, content: bytes, voice: str) -> None:
            self.content = content
            self.headers = {"content-type": "audio/mpeg"}
            self._voice = voice

        def raise_for_status(self) -> None:
            return None

    class FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> FakeAsyncClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(
            self, url: str, headers: dict | None = None, json: dict | None = None
        ) -> FakeResponse:
            payload = json or {}
            calls.append({"url": url, "headers": headers or {}, "json": payload})
            voice = str(payload.get("voice") or "unknown")
            return FakeResponse(f"FAKE-MP3:{voice}".encode(), voice)

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    return calls


@pytest.fixture
def client(tmp_db, llm_env, mock_llm) -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c


@pytest.fixture
def local_app_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Non-production app env (features/env.feature — локальный запуск)."""
    monkeypatch.setenv("ZH_APP_ENV", "local")
    monkeypatch.delenv("ZH_LISTENING_DAILY_LIMIT", raising=False)
    monkeypatch.delenv("ZH_QUOTA_TIMEZONE", raising=False)


@pytest.fixture
def production_app_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Production app env; daily listening quota applies when implemented."""
    monkeypatch.setenv("ZH_APP_ENV", "production")
    monkeypatch.delenv("ZH_LISTENING_DAILY_LIMIT", raising=False)
    monkeypatch.delenv("ZH_QUOTA_TIMEZONE", raising=False)
