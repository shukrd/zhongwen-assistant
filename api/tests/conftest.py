"""Shared fixtures: temp SQLite + mocked LLM/TTS/STT (no network)."""

from __future__ import annotations

import json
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
def stt_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STT_API_KEY", "stt-test-key")
    monkeypatch.setenv("STT_BASE_URL", "https://stt.test/v1")
    monkeypatch.setenv("STT_MODEL", "whisper-1")


@pytest.fixture
def mock_llm(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Replace chat_completion; records calls. Extract JSON when extract prompt used."""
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
        if "信息抽取" in system or "提取事实" in (messages[-1].get("content") if messages else ""):
            return json.dumps(
                {
                    "user_notes": ["住在上海"],
                    "user_interests": ["喜欢喝茶"],
                    "user_display_name": None,
                    "assistant_self_facts": ["喜欢看书"],
                },
                ensure_ascii=False,
            )
        # STT post-correction: echo the ASR line unchanged by default.
        if "语音识别纠错" in system or "语音识别原文" in (
            messages[-1].get("content") if messages else ""
        ):
            content = messages[-1].get("content", "") if messages else ""
            marker = "语音识别原文："
            if marker in content:
                rest = content.split(marker, 1)[1]
                line = rest.split("\n", 1)[0].strip()
                if line:
                    return line
            return "你好，我在学习中文。"
        if any("自我介绍" in m.get("content", "") for m in messages):
            return "你好！我是小美。我们一起学中文吧！"
        # Second-session style: echo whether memory appears in system prompt.
        if "住在上海" in system or "喜欢看书" in system:
            return "我记得你住在上海。我也喜欢看书。"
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
            # Distinct bytes per voice so female ≠ male can be asserted.
            return FakeResponse(f"FAKE-MP3:{voice}".encode(), voice)

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    return calls


@pytest.fixture
def mock_stt_http(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Mock httpx inside stt.transcribe; records multipart posts, returns JSON text."""
    calls: list[dict[str, Any]] = []

    class FakeResponse:
        def __init__(self, text: str) -> None:
            self._payload = {"text": text}
            self.headers = {"content-type": "application/json"}

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, str]:
            return self._payload

    class FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> FakeAsyncClient:
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def post(
            self,
            url: str,
            headers: dict | None = None,
            data: dict | None = None,
            files: dict | None = None,
            json: dict | None = None,
        ) -> FakeResponse:
            file_meta: dict[str, Any] = {}
            if files and "file" in files:
                name, content, mime = files["file"]
                file_meta = {
                    "filename": name,
                    "nbytes": len(content) if content is not None else 0,
                    "content_type": mime,
                }
            calls.append(
                {
                    "url": url,
                    "headers": headers or {},
                    "data": data or {},
                    "files": file_meta,
                    "json": json,
                }
            )
            return FakeResponse("你好，我在学习中文。")

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)
    return calls


@pytest.fixture
def client(tmp_db, llm_env, mock_llm) -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
