"""Режим аудирования: статический каталог тем (генерация и TTS — в следующих эндпоинтах)."""

from __future__ import annotations

from typing import Any

# Фиксированный каталог для GET /listening/topics; title — китайские подсказки для UI.
TOPICS: list[dict[str, str]] = [
    {"id": "morning", "title": "早上的生活"},
    {"id": "food", "title": "吃东西"},
    {"id": "school", "title": "在学校"},
    {"id": "friends", "title": "朋友"},
    {"id": "weather", "title": "天气"},
    {"id": "shopping", "title": "买东西"},
    {"id": "family", "title": "家人"},
    {"id": "travel", "title": "出门旅行"},
]


def list_topics() -> list[dict[str, str]]:
    return [dict(t) for t in TOPICS]


def get_topic(topic_id: str) -> dict[str, str] | None:
    for topic in TOPICS:
        if topic["id"] == topic_id:
            return dict(topic)
    return None


def topics_payload() -> dict[str, Any]:
    return {"topics": list_topics()}
