"""Pinyin + HSK highlight helpers (no LLM/STT/TTS)."""

from __future__ import annotations

from app import learning


def test_annotate_pinyin_for_chinese() -> None:
    pinyin, segments = learning.annotate("你好！今天天气很好。", "hsk1")
    assert pinyin
    assert "nǐ" in pinyin
    assert "hǎo" in pinyin
    assert segments
    assert "".join(s.text for s in segments) == "你好！今天天气很好。"


def test_highlight_words_above_level() -> None:
    # 经验 is HSK3 in the embedded list → highlight for hsk1, not for hsk3.
    _, segs_hsk1 = learning.annotate("这是经验。", "hsk1")
    highlighted = [s.text for s in segs_hsk1 if s.highlight]
    assert "经验" in highlighted

    _, segs_hsk3 = learning.annotate("这是经验。", "hsk3")
    highlighted3 = [s.text for s in segs_hsk3 if s.highlight]
    assert "经验" not in highlighted3


def test_safe_annotate_never_raises() -> None:
    pinyin, segments = learning.safe_annotate("你好", "hsk1")
    assert pinyin is not None
    assert segments is not None


def test_normalize_level() -> None:
    assert learning.normalize_level("HSK2") == "hsk2"
    assert learning.normalize_level("bogus") == "hsk1"
