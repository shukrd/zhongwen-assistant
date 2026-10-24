"""Unit tests: fact merge dedup/limit and LLM extract JSON parsing."""

from app.db import merge_string_list
from app.llm import parse_extracted_facts


def test_merge_dedup_normalized() -> None:
    merged, added = merge_string_list(
        ["住在上海"],
        ["住在上海", " 住在上海 ", "喜欢猫"],
    )
    assert merged == ["住在上海", "喜欢猫"]
    assert added == ["喜欢猫"]


def test_merge_respects_limit_keeps_newest() -> None:
    existing = [f"n{i}" for i in range(18)]
    incoming = ["a", "b", "c", "d"]
    merged, added = merge_string_list(existing, incoming, limit=20)
    assert len(merged) == 20
    assert merged[-4:] == ["a", "b", "c", "d"]
    assert added == ["a", "b", "c", "d"]
    assert "n0" not in merged
    assert "n1" not in merged


def test_parse_extracted_facts_plain_json() -> None:
    raw = '{"user_notes":["住在上海"],"user_interests":[],"user_display_name":"小明","assistant_self_facts":["喜欢茶"]}'
    facts = parse_extracted_facts(raw)
    assert facts.user_notes == ["住在上海"]
    assert facts.user_display_name == "小明"
    assert facts.assistant_self_facts == ["喜欢茶"]


def test_parse_extracted_facts_fenced() -> None:
    raw = """```json
{"user_notes": [], "user_interests": ["音乐"], "user_display_name": null, "assistant_self_facts": []}
```"""
    facts = parse_extracted_facts(raw)
    assert facts.user_interests == ["音乐"]
    assert facts.user_display_name is None
