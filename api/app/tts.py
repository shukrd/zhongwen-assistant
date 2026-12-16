"""OpenAI-compatible audio speech (TTS) client. Separate from LLM."""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

# Stable profile ids (onboarding) → provider voice names.
# Override via TTS_VOICE_MAP JSON.
# OpenAI / gpt-*-tts defaults:
_DEFAULT_VOICE_MAP_OPENAI: dict[str, str] = {
    "zh-CN-female-1": "nova",
    "zh-CN-male-1": "onyx",
}
# qwen-audio-3.0-tts-plus (AITUNNEL / DashScope): female + male flagship voices.
_DEFAULT_VOICE_MAP_QWEN: dict[str, str] = {
    "zh-CN-female-1": "longanlingxin",
    "zh-CN-male-1": "longanlufeng",
}

_OPENAI_PROVIDER_VOICES = frozenset(
    {
        "alloy",
        "echo",
        "fable",
        "onyx",
        "nova",
        "shimmer",
        "ash",
        "ballad",
        "coral",
        "sage",
        "verse",
    }
)
_QWEN_PROVIDER_VOICES = frozenset(
    {
        "longanlingxin",
        "longanlufeng",
        "longanfengyue",
        "longanyuanfei",
        "longanlingxi",
        "longanxiaoxin",
        "longanhuan",
        "longanhuan_v3.6",
    }
)


class TtsNotConfiguredError(RuntimeError):
    """Raised when TTS env is missing or incomplete."""


class TtsResult:
    __slots__ = ("audio", "media_type", "provider_voice", "voice_id")

    def __init__(
        self,
        *,
        audio: bytes,
        media_type: str,
        provider_voice: str,
        voice_id: str,
    ) -> None:
        self.audio = audio
        self.media_type = media_type
        self.provider_voice = provider_voice
        self.voice_id = voice_id


def _tts_model() -> str:
    return (os.getenv("TTS_MODEL") or "tts-1").strip()


def _uses_qwen_voices() -> bool:
    provider = (os.getenv("TTS_PROVIDER") or "").strip().lower()
    model = _tts_model().lower()
    return provider in {"qwen", "dashscope"} or "qwen" in model


def _default_voice_map() -> dict[str, str]:
    if _uses_qwen_voices():
        return dict(_DEFAULT_VOICE_MAP_QWEN)
    return dict(_DEFAULT_VOICE_MAP_OPENAI)


def _known_provider_voices() -> frozenset[str]:
    return _OPENAI_PROVIDER_VOICES | _QWEN_PROVIDER_VOICES


def _settings() -> tuple[str, str, str]:
    api_key = (os.getenv("TTS_API_KEY") or "").strip()
    base_url = (os.getenv("TTS_BASE_URL") or "").strip().rstrip("/")
    model = _tts_model()
    if not api_key or not base_url:
        raise TtsNotConfiguredError(
            "TTS is not configured. Set TTS_API_KEY and TTS_BASE_URL in api/.env"
        )
    return api_key, base_url, model


def ensure_configured() -> None:
    """Raise TtsNotConfiguredError if TTS env is incomplete."""
    _settings()


def _parse_voice_map_pairs(raw: str) -> dict[str, str]:
    """Amvera-safe override: voice_id:provider_voice comma-separated (no JSON quotes)."""
    out: dict[str, str] = {}
    for chunk in raw.split(","):
        piece = chunk.strip()
        if not piece:
            continue
        if ":" not in piece:
            raise RuntimeError(
                "TTS_VOICE_MAP_PAIRS: ожидается voice_id:provider_voice через запятую"
            )
        voice_id, _, provider_voice = piece.partition(":")
        voice_id = voice_id.strip()
        provider_voice = provider_voice.strip()
        if not voice_id or not provider_voice:
            raise RuntimeError(
                "TTS_VOICE_MAP_PAIRS: пустой voice_id или provider_voice"
            )
        out[voice_id] = provider_voice
    return out


def _parse_json_object_env(raw: str, *, name: str) -> dict[str, Any]:
    """Parse JSON object from env; tolerate one layer of outer quotes (PaaS UIs)."""
    text = raw.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1].strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{name} must be valid JSON object") from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"{name} must be a JSON object")
    return data


def voice_map() -> dict[str, str]:
    """voice_id → provider voice name."""
    out = _default_voice_map()
    pairs_raw = (os.getenv("TTS_VOICE_MAP_PAIRS") or "").strip()
    if pairs_raw:
        out.update(_parse_voice_map_pairs(pairs_raw))
    json_raw = (os.getenv("TTS_VOICE_MAP") or "").strip()
    if json_raw:
        data = _parse_json_object_env(json_raw, name="TTS_VOICE_MAP")
        for key, value in data.items():
            if isinstance(key, str) and isinstance(value, str) and key and value:
                out[key] = value
    return out


def resolve_provider_voice(
    *,
    voice_id: str | None = None,
    voice: str | None = None,
) -> tuple[str, str]:
    """Return (voice_id_used, provider_voice).

    Preference: explicit provider `voice` if recognized; else map `voice_id`;
    else treat bare `voice` as voice_id and map it.
    """
    mapping = voice_map()
    known = _known_provider_voices() | frozenset(mapping.values())

    if voice and voice.strip() in known:
        vid = voice_id.strip() if voice_id and voice_id.strip() else voice.strip()
        return vid, voice.strip()

    candidate = (voice_id or voice or "").strip()
    if not candidate:
        raise ValueError("voice_id or voice is required")

    if candidate in mapping:
        return candidate, mapping[candidate]

    # Allow passing a raw provider voice as voice_id for experiments.
    if candidate in known:
        return candidate, candidate

    raise ValueError(f"Unknown voice_id: {candidate}")


async def synthesize(
    *,
    text: str,
    voice_id: str | None = None,
    voice: str | None = None,
) -> TtsResult:
    """Call OpenAI-compatible POST {TTS_BASE_URL}/audio/speech → audio bytes."""
    api_key, base_url, model = _settings()
    text = text.strip()
    if not text:
        raise ValueError("text is empty")

    resolved_id, provider_voice = resolve_provider_voice(
        voice_id=voice_id, voice=voice
    )
    payload: dict[str, Any] = {
        "model": model,
        "input": text,
        "voice": provider_voice,
        "response_format": "mp3",
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    url = f"{base_url}/audio/speech"
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        audio = resp.content

    if not audio:
        raise RuntimeError("Empty TTS audio response")

    media_type = resp.headers.get("content-type") or "audio/mpeg"
    if ";" in media_type:
        media_type = media_type.split(";", 1)[0].strip()
    if not media_type.startswith("audio/"):
        media_type = "audio/mpeg"

    return TtsResult(
        audio=audio,
        media_type=media_type,
        provider_voice=provider_voice,
        voice_id=resolved_id,
    )
