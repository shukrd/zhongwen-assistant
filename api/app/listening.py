"""Режим аудирования: каталог тем; генерация рассказа — LLM + TTS в POST /listening."""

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


def compute_score(
    *,
    speed_used_slow: bool,
    play_count: int,
    wrong_count: int,
) -> int:
    """Оценка понимания 0–10: штрафы за 0.9, повторы и неверные ответы."""
    speed_penalty = 1 if speed_used_slow else 0
    replay_penalty = min(max(int(play_count) - 1, 0), 2)
    answer_penalty = 2 * max(int(wrong_count), 0)
    return max(0, 10 - speed_penalty - replay_penalty - answer_penalty)


def questions_for_client(
    questions: list[dict[str, Any]],
    *,
    include_answers: bool,
) -> list[dict[str, Any]]:
    """Публичный вид вопросов: без answer_index до сдачи."""
    out: list[dict[str, Any]] = []
    for q in questions:
        item: dict[str, Any] = {
            "prompt": q["prompt"],
            "choices": list(q["choices"]),
        }
        if include_answers:
            item["answer_index"] = q["answer_index"]
        out.append(item)
    return out


def count_wrong_answers(
    questions: list[dict[str, Any]], answers: list[int]
) -> int:
    if len(answers) != len(questions):
        raise ValueError("answers length must match questions")
    wrong = 0
    for question, selected in zip(questions, answers, strict=True):
        if int(selected) != int(question["answer_index"]):
            wrong += 1
    return wrong
