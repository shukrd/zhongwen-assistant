"""STT module: configuration and validation (no network)."""

from __future__ import annotations

import pytest

from app import stt


def test_ensure_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STT_API_KEY", raising=False)
    monkeypatch.delenv("STT_BASE_URL", raising=False)
    with pytest.raises(stt.SttNotConfiguredError):
        stt.ensure_configured()

    monkeypatch.setenv("STT_API_KEY", "k")
    monkeypatch.setenv("STT_BASE_URL", "https://stt.test/v1")
    stt.ensure_configured()


def test_validate_audio_rejects_empty() -> None:
    with pytest.raises(stt.SttBadAudioError, match="empty"):
        stt._validate_audio(b"", "audio/webm")


def test_guess_filename_adds_extension() -> None:
    assert stt._guess_filename("clip", "audio/webm") == "clip.webm"
    assert stt._guess_filename("clip.mp4", "audio/mp4") == "clip.mp4"
