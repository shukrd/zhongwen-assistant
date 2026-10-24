"""Shared fixtures: temp SQLite + mocked LLM (no network)."""

from __future__ import annotations

import json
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
        if any("自我介绍" in m.get("content", "") for m in messages):
            return "你好！我是小美。我们一起学中文吧！"
        # Second-session style: echo whether memory appears in system prompt.
        if "住在上海" in system or "喜欢看书" in system:
            return "我记得你住在上海。我也喜欢看书。"
        return "你好！今天天气很好。"

    monkeypatch.setattr(llm, "chat_completion", fake_chat_completion)
    return calls


@pytest.fixture
def client(tmp_db, llm_env, mock_llm) -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
