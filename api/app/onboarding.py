"""Pick a Chinese given name and placeholder voice_id by gender."""

from __future__ import annotations

import random
from typing import Literal

Gender = Literal["female", "male"]

_FEMALE_NAMES = ("小美", "小芳", "丽丽", "晓红", "婷婷", "小雪", "佳佳", "雨萱")
_MALE_NAMES = ("小明", "小刚", "志强", "建国", "伟强", "浩然", "子轩", "俊杰")

# Stable profile ids; mapped to provider voices in tts.voice_map() / TTS_VOICE_MAP.
_VOICE_BY_GENDER: dict[Gender, str] = {
    "female": "zh-CN-female-1",
    "male": "zh-CN-male-1",
}


def pick_name(gender: Gender) -> str:
    pool = _FEMALE_NAMES if gender == "female" else _MALE_NAMES
    return random.choice(pool)


def pick_voice_id(gender: Gender) -> str:
    return _VOICE_BY_GENDER[gender]
