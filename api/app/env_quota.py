"""Дневной лимит генерации упражнений аудирования на production."""

from __future__ import annotations

import os
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import db


class ListeningQuotaExceeded(Exception):
    """Превышен лимит успешных POST /listening за календарные сутки."""


def is_production() -> bool:
    return (os.getenv("ZH_APP_ENV") or "").strip().lower() == "production"


def listening_daily_limit() -> int:
    raw = (os.getenv("ZH_LISTENING_DAILY_LIMIT") or "2").strip()
    try:
        limit = int(raw)
    except ValueError:
        return 2
    return max(limit, 0)


def quota_timezone() -> ZoneInfo:
    name = (os.getenv("ZH_QUOTA_TIMEZONE") or "UTC").strip() or "UTC"
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def _parse_created_at(raw: str) -> datetime:
    text = (raw or "").strip()
    if not text:
        return datetime.min.replace(tzinfo=timezone.utc)
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def count_listening_generations_on_date(
    *,
    user_id: str,
    local_date: date,
    tz: ZoneInfo | None = None,
) -> int:
    """Число успешно сохранённых упражнений за календарный день в TZ квоты."""
    zone = tz or quota_timezone()
    count = 0
    for exercise in db.get_listening_exercises(user_id):
        created = _parse_created_at(exercise.created_at).astimezone(zone)
        if created.date() == local_date:
            count += 1
    return count


def ensure_listening_generation_allowed(
    *,
    user_id: str = "default",
    now: datetime | None = None,
) -> None:
    """Проверить квоту до вызова LLM/TTS. На non-production — no-op."""
    if not is_production():
        return
    limit = listening_daily_limit()
    if limit == 0:
        raise ListeningQuotaExceeded(
            "Дневной лимит генерации аудирования исчерпан (0 в сутки)."
        )
    tz = quota_timezone()
    moment = now or datetime.now(timezone.utc)
    local_today = moment.astimezone(tz).date()
    used = count_listening_generations_on_date(
        user_id=user_id, local_date=local_today, tz=tz
    )
    if used >= limit:
        raise ListeningQuotaExceeded(
            f"Дневной лимит генерации аудирования исчерпан ({limit} в сутки)."
        )