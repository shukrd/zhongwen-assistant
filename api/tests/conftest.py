"""Shared fixtures: temp SQLite + mocked LLM (no network)."""

from __future__ import annotations

from collections.abc import Iterator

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
def mock_llm(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Replace chat_completion; records calls."""
    calls: list[dict] = []

    async def fake_chat_completion(*, system: str, messages: list[dict[str, str]]) -> str:
        calls.append({"system": system, "messages": messages})
        if any("自我介绍" in m.get("content", "") for m in messages):
            return "你好！我是小美。我们一起学中文吧！"
        return "你好！今天天气很好。"

    monkeypatch.setattr(llm, "chat_completion", fake_chat_completion)
    return calls


@pytest.fixture
def client(tmp_db, llm_env, mock_llm) -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
