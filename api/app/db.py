"""SQLite profiles: single local user `default`, one assistant after onboarding."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = DATA_DIR / "app.db"

Gender = Literal["female", "male"]


@dataclass
class Assistant:
    gender: Gender
    name: str
    voice_id: str
    self_facts: list[str]
    created_at: str


@dataclass
class User:
    id: str
    level: str
    notes: list[str]
    interests: list[str]
    display_name: str | None = None


def _connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                display_name TEXT,
                level TEXT NOT NULL DEFAULT 'hsk1',
                notes TEXT NOT NULL DEFAULT '[]',
                interests TEXT NOT NULL DEFAULT '[]'
            );

            CREATE TABLE IF NOT EXISTS assistants (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                gender TEXT NOT NULL,
                name TEXT NOT NULL,
                voice_id TEXT NOT NULL,
                self_facts TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO users (id, level, notes, interests)
            VALUES ('default', 'hsk1', '[]', '[]')
            """
        )
        conn.commit()


def _parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    data = json.loads(raw)
    if not isinstance(data, list):
        return []
    return [str(x) for x in data]


def get_user(user_id: str = "default") -> User:
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        # Should not happen after init_db seeds `default`.
        raise RuntimeError(f"user {user_id!r} missing after init_db")
    return User(
        id=row["id"],
        display_name=row["display_name"],
        level=row["level"],
        notes=_parse_json_list(row["notes"]),
        interests=_parse_json_list(row["interests"]),
    )


def get_assistant() -> Assistant | None:
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT * FROM assistants WHERE id = 1").fetchone()
    if row is None:
        return None
    return Assistant(
        gender=row["gender"],  # type: ignore[arg-type]
        name=row["name"],
        voice_id=row["voice_id"],
        self_facts=_parse_json_list(row["self_facts"]),
        created_at=row["created_at"],
    )


def create_assistant(*, gender: Gender, name: str, voice_id: str) -> Assistant:
    init_db()
    created_at = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO assistants (id, gender, name, voice_id, self_facts, created_at)
            VALUES (1, ?, ?, ?, '[]', ?)
            """,
            (gender, name, voice_id, created_at),
        )
        conn.commit()
    return Assistant(
        gender=gender,
        name=name,
        voice_id=voice_id,
        self_facts=[],
        created_at=created_at,
    )


def assistant_to_dict(a: Assistant) -> dict[str, Any]:
    return {
        "gender": a.gender,
        "name": a.name,
        "voice_id": a.voice_id,
        "self_facts": a.self_facts,
        "created_at": a.created_at,
    }


def user_to_dict(u: User) -> dict[str, Any]:
    return {
        "id": u.id,
        "display_name": u.display_name,
        "level": u.level,
        "notes": u.notes,
        "interests": u.interests,
    }
