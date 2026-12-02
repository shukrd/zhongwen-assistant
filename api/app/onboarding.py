"""Map onboarding gender to a stable TTS voice_id."""

from __future__ import annotations

from typing import Literal

Gender = Literal["female", "male"]

# Stable profile ids; mapped to provider voices in tts.voice_map() / TTS_VOICE_MAP.
_VOICE_BY_GENDER: dict[Gender, str] = {
    "female": "zh-CN-female-1",
    "male": "zh-CN-male-1",
}


def pick_voice_id(gender: Gender) -> str:
    return _VOICE_BY_GENDER[gender]
