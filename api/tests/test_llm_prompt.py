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
    assert "HSK1" in prompt


def test_build_system_prompt_adapts_to_hsk3() -> None:
    assistant = Assistant(
        gender="male",
        name="小明",
        voice_id="zh-CN-male-1",
        self_facts=[],
        created_at="2026-01-01T00:00:00+00:00",
    )
    user = User(id="default", level="hsk3", notes=[], interests=[])
    prompt = build_system_prompt(assistant, user)
    assert "HSK3" in prompt
    assert "HSK1–3" in prompt or "HSK1-3" in prompt
