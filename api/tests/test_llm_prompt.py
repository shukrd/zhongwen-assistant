"""System prompt includes profile fields and HSK guidance."""

from app.db import Assistant, User
from app.llm import build_system_prompt


def test_build_system_prompt_includes_name_and_level() -> None:
    assistant = Assistant(
        gender="female",
        name="小美",
        voice_id="zh-CN-female-1",
        self_facts=["喜欢喝茶"],
        created_at="2026-01-01T00:00:00+00:00",
    )
    user = User(id="default", level="hsk1", notes=["初学者"], interests=["旅行"])
    prompt = build_system_prompt(assistant, user)
    assert "小美" in prompt
    assert "HSK1" in prompt or "hsk1" in prompt.lower()
    assert "喜欢喝茶" in prompt
    assert "初学者" in prompt
