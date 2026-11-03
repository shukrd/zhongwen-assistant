"""OpenAI-compatible audio transcription (STT) client. Separate from LLM/TTS modules."""

from __future__ import annotations

import os
from typing import Any

import httpx

# Common browser MediaRecorder / upload types we accept at the BFF.
_ACCEPTED_AUDIO_PREFIXES = (
    "audio/",
    "video/webm",  # some browsers label webm audio this way
)


class SttNotConfiguredError(RuntimeError):
    """Raised when STT env is missing or incomplete."""


class SttBadAudioError(ValueError):
    """Raised when uploaded audio is empty or unusable."""


def _settings() -> tuple[str, str, str]:
    api_key = (os.getenv("STT_API_KEY") or "").strip()
    base_url = (os.getenv("STT_BASE_URL") or "").strip().rstrip("/")
    model = (os.getenv("STT_MODEL") or "whisper-1").strip()
    if not api_key or not base_url:
        raise SttNotConfiguredError(
            "STT is not configured. Set STT_API_KEY and STT_BASE_URL in api/.env"
        )
    return api_key, base_url, model


def ensure_configured() -> None:
    """Raise SttNotConfiguredError if STT env is incomplete."""
    _settings()


def _guess_filename(filename: str | None, content_type: str | None) -> str:
    name = (filename or "").strip() or "audio"
    if "." in name.rsplit("/", 1)[-1]:
        return name
    ct = (content_type or "").split(";", 1)[0].strip().lower()
    ext_map = {
        "audio/webm": ".webm",
        "video/webm": ".webm",
        "audio/mp4": ".mp4",
        "audio/mpeg": ".mp3",
        "audio/mp3": ".mp3",
        "audio/ogg": ".ogg",
        "audio/wav": ".wav",
        "audio/x-wav": ".wav",
        "audio/flac": ".flac",
        "audio/m4a": ".m4a",
        "audio/x-m4a": ".m4a",
    }
    return name + ext_map.get(ct, ".webm")


def _validate_audio(audio: bytes, content_type: str | None) -> None:
    if not audio:
        raise SttBadAudioError("audio file is empty")
    ct = (content_type or "").split(";", 1)[0].strip().lower()
    if ct and not any(ct.startswith(p) for p in _ACCEPTED_AUDIO_PREFIXES):
        # Still allow unknown/empty content-type from some clients; reject clear non-audio.
        if ct.startswith("text/") or ct in ("application/json", "application/xml"):
            raise SttBadAudioError(f"unsupported content type: {ct}")


async def transcribe(
    *,
    audio: bytes,
    filename: str | None = None,
    content_type: str | None = None,
    language: str = "zh",
    prompt: str | None = None,
) -> str:
    """Call OpenAI-compatible POST {STT_BASE_URL}/audio/transcriptions → text.

    Optional ``prompt`` biases vocabulary/context (Whisper-compatible).
    """
    api_key, base_url, model = _settings()
    _validate_audio(audio, content_type)

    name = _guess_filename(filename, content_type)
    mime = (content_type or "application/octet-stream").split(";", 1)[0].strip()
    headers = {"Authorization": f"Bearer {api_key}"}
    data: dict[str, Any] = {"model": model}
    if language.strip():
        data["language"] = language.strip()
    prompt_text = (prompt or "").strip()
    if prompt_text:
        data["prompt"] = prompt_text

    files = {"file": (name, audio, mime)}
    url = f"{base_url}/audio/transcriptions"
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(url, headers=headers, data=data, files=files)
        resp.raise_for_status()
        payload = resp.json()

    text = payload.get("text") if isinstance(payload, dict) else None
    if not isinstance(text, str):
        raise RuntimeError("Unexpected STT response shape")
    text = text.strip()
    if not text:
        raise SttBadAudioError("transcription returned empty text")
    return text
