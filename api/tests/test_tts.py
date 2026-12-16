"""TTS module: voice mapping (no network)."""

from __future__ import annotations

import pytest

from app import tts


def test_default_voice_map_female_neq_male(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TTS_MODEL", "tts-1")
    monkeypatch.delenv("TTS_PROVIDER", raising=False)
    monkeypatch.delenv("TTS_VOICE_MAP", raising=False)
    mapping = tts.voice_map()
    assert mapping["zh-CN-female-1"] == "nova"
    assert mapping["zh-CN-male-1"] == "onyx"
    assert mapping["zh-CN-female-1"] != mapping["zh-CN-male-1"]


def test_qwen_default_voice_map(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TTS_MODEL", "qwen-audio-3.0-tts-plus")
    monkeypatch.delenv("TTS_PROVIDER", raising=False)
    monkeypatch.delenv("TTS_VOICE_MAP", raising=False)
    mapping = tts.voice_map()
    assert mapping["zh-CN-female-1"] == "longanlingxin"
    assert mapping["zh-CN-male-1"] == "longanlufeng"


def test_resolve_provider_voice_by_voice_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TTS_MODEL", "tts-1")
    monkeypatch.delenv("TTS_PROVIDER", raising=False)
    monkeypatch.delenv("TTS_VOICE_MAP", raising=False)
    vid, voice = tts.resolve_provider_voice(voice_id="zh-CN-female-1")
    assert vid == "zh-CN-female-1"
    assert voice == "nova"
    vid, voice = tts.resolve_provider_voice(voice_id="zh-CN-male-1")
    assert voice == "onyx"


def test_resolve_qwen_provider_voice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TTS_MODEL", "qwen-audio-3.0-tts-plus")
    monkeypatch.delenv("TTS_VOICE_MAP", raising=False)
    _, voice = tts.resolve_provider_voice(voice_id="zh-CN-female-1")
    assert voice == "longanlingxin"
    _, voice = tts.resolve_provider_voice(voice="longanlufeng")
    assert voice == "longanlufeng"


def test_voice_map_pairs_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TTS_VOICE_MAP", raising=False)
    monkeypatch.setenv(
        "TTS_VOICE_MAP_PAIRS",
        "zh-CN-female-1:shimmer,zh-CN-male-1:echo",
    )
    assert tts.voice_map()["zh-CN-female-1"] == "shimmer"
    assert tts.voice_map()["zh-CN-male-1"] == "echo"


def test_voice_map_strips_outer_quotes_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "TTS_VOICE_MAP",
        '\'{"zh-CN-female-1":"shimmer","zh-CN-male-1":"echo"}\'',
    )
    assert tts.voice_map()["zh-CN-female-1"] == "shimmer"


def test_resolve_provider_voice_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "TTS_VOICE_MAP",
        '{"zh-CN-female-1":"shimmer","zh-CN-male-1":"echo"}',
    )
    _, voice = tts.resolve_provider_voice(voice_id="zh-CN-female-1")
    assert voice == "shimmer"
    _, voice = tts.resolve_provider_voice(voice_id="zh-CN-male-1")
    assert voice == "echo"


def test_resolve_unknown_voice_id() -> None:
    with pytest.raises(ValueError, match="Unknown voice_id"):
        tts.resolve_provider_voice(voice_id="no-such-voice")


def test_ensure_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TTS_API_KEY", raising=False)
    monkeypatch.delenv("TTS_BASE_URL", raising=False)
    with pytest.raises(tts.TtsNotConfiguredError):
        tts.ensure_configured()

    monkeypatch.setenv("TTS_API_KEY", "k")
    monkeypatch.setenv("TTS_BASE_URL", "https://tts.test/v1")
    tts.ensure_configured()
