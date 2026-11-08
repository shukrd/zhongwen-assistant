"""SQLite profiles + sessions: single local user `default`, one assistant after onboarding."""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = DATA_DIR / "app.db"

Gender = Literal["female", "male"]
MAX_FACT_LIST = 20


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


@dataclass
class Session:
    id: str
    user_id: str
    started_at: str
    ended_at: str | None


@dataclass
class Message:
    id: int
    session_id: str
    role: str
    content: str
    created_at: str


@dataclass
class ListeningExercise:
    """Сохранённое упражнение аудирования: текст, тема, уровень и ссылка на mp3."""

    id: str
    user_id: str
    topic_id: str
    topic_title: str
    level: str
    text: str
    created_at: str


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

            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL DEFAULT 'default',
                started_at TEXT NOT NULL,
                ended_at TEXT
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(id)
            );

            CREATE INDEX IF NOT EXISTS idx_messages_session
                ON messages(session_id, id);
            CREATE INDEX IF NOT EXISTS idx_sessions_open
                ON sessions(user_id, ended_at);

            CREATE TABLE IF NOT EXISTS listening_exercises (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL DEFAULT 'default',
                topic_id TEXT NOT NULL,
                topic_title TEXT NOT NULL,
                level TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_listening_exercises_user
                ON listening_exercises(user_id, created_at DESC);
            """
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO users (id, level, notes, interests)
            VALUES ('default', 'hsk1', '[]', '[]')
            """
        )
        conn.commit()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    data = json.loads(raw)
    if not isinstance(data, list):
        return []
    return [str(x) for x in data]


def _normalize_fact(value: str) -> str:
    return " ".join(value.strip().casefold().split())


def merge_string_list(
    existing: list[str],
    incoming: list[str],
    *,
    limit: int = MAX_FACT_LIST,
) -> tuple[list[str], list[str]]:
    """Append new facts with normalized dedup; keep newest when over limit.

    Returns (merged_list, actually_added).
    """
    merged = list(existing)
    seen = {_normalize_fact(x) for x in merged if _normalize_fact(x)}
    added: list[str] = []
    for raw in incoming:
        if not isinstance(raw, str):
            continue
        item = raw.strip()
        key = _normalize_fact(item)
        if not key or key in seen:
            continue
        seen.add(key)
        merged.append(item)
        added.append(item)
    if len(merged) > limit:
        merged = merged[-limit:]
    return merged, added


def get_user(user_id: str = "default") -> User:
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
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
    created_at = _now()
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


def update_user_profile(
    *,
    user_id: str = "default",
    notes: list[str] | None = None,
    interests: list[str] | None = None,
    display_name: str | None = None,
    set_display_name: bool = False,
) -> User:
    """Update user lists / optional display_name. Does not touch level unless needed."""
    init_db()
    user = get_user(user_id)
    new_notes = notes if notes is not None else user.notes
    new_interests = interests if interests is not None else user.interests
    new_display = display_name if set_display_name else user.display_name
    with _connect() as conn:
        conn.execute(
            """
            UPDATE users
            SET notes = ?, interests = ?, display_name = ?
            WHERE id = ?
            """,
            (
                json.dumps(new_notes, ensure_ascii=False),
                json.dumps(new_interests, ensure_ascii=False),
                new_display,
                user_id,
            ),
        )
        conn.commit()
    return get_user(user_id)


def update_user_level(level: str, *, user_id: str = "default") -> User:
    """Persist learner HSK band (e.g. hsk1 / hsk2 / hsk3)."""
    init_db()
    with _connect() as conn:
        conn.execute(
            "UPDATE users SET level = ? WHERE id = ?",
            (level, user_id),
        )
        conn.commit()
    return get_user(user_id)


def update_assistant_self_facts(self_facts: list[str]) -> Assistant:
    """Update only self_facts; never touch name / gender / voice_id."""
    init_db()
    assistant = get_assistant()
    if assistant is None:
        raise RuntimeError("assistant missing")
    with _connect() as conn:
        conn.execute(
            "UPDATE assistants SET self_facts = ? WHERE id = 1",
            (json.dumps(self_facts, ensure_ascii=False),),
        )
        conn.commit()
    updated = get_assistant()
    assert updated is not None
    return updated


def get_open_session(user_id: str = "default") -> Session | None:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT * FROM sessions
            WHERE user_id = ? AND ended_at IS NULL
            ORDER BY started_at DESC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
    if row is None:
        return None
    return Session(
        id=row["id"],
        user_id=row["user_id"],
        started_at=row["started_at"],
        ended_at=row["ended_at"],
    )


def get_session(session_id: str) -> Session | None:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
    if row is None:
        return None
    return Session(
        id=row["id"],
        user_id=row["user_id"],
        started_at=row["started_at"],
        ended_at=row["ended_at"],
    )


def create_session(user_id: str = "default") -> Session:
    init_db()
    session = Session(
        id=str(uuid.uuid4()),
        user_id=user_id,
        started_at=_now(),
        ended_at=None,
    )
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO sessions (id, user_id, started_at, ended_at)
            VALUES (?, ?, ?, NULL)
            """,
            (session.id, session.user_id, session.started_at),
        )
        conn.commit()
    return session


def end_session(session_id: str) -> Session:
    init_db()
    ended_at = _now()
    with _connect() as conn:
        conn.execute(
            "UPDATE sessions SET ended_at = ? WHERE id = ? AND ended_at IS NULL",
            (ended_at, session_id),
        )
        conn.commit()
    session = get_session(session_id)
    if session is None:
        raise RuntimeError(f"session {session_id!r} missing")
    return session


def add_message(session_id: str, role: str, content: str) -> Message:
    init_db()
    created_at = _now()
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO messages (session_id, role, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (session_id, role, content, created_at),
        )
        conn.commit()
        msg_id = int(cur.lastrowid)
    return Message(
        id=msg_id,
        session_id=session_id,
        role=role,
        content=content,
        created_at=created_at,
    )


def get_session_messages(session_id: str) -> list[Message]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM messages
            WHERE session_id = ?
            ORDER BY id ASC
            """,
            (session_id,),
        ).fetchall()
    return [
        Message(
            id=row["id"],
            session_id=row["session_id"],
            role=row["role"],
            content=row["content"],
            created_at=row["created_at"],
        )
        for row in rows
    ]


def session_to_dict(s: Session, *, include_messages: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": s.id,
        "user_id": s.user_id,
        "started_at": s.started_at,
        "ended_at": s.ended_at,
    }
    if include_messages:
        out["messages"] = [message_to_dict(m) for m in get_session_messages(s.id)]
    return out


def message_to_dict(m: Message) -> dict[str, Any]:
    return {
        "id": m.id,
        "role": m.role,
        "content": m.content,
        "created_at": m.created_at,
    }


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


def listening_dir() -> Path:
    path = DATA_DIR / "listening"
    path.mkdir(parents=True, exist_ok=True)
    return path


def listening_audio_path(exercise_id: str) -> Path:
    return listening_dir() / f"{exercise_id}.mp3"


def _row_to_listening_exercise(row: sqlite3.Row) -> ListeningExercise:
    return ListeningExercise(
        id=row["id"],
        user_id=row["user_id"],
        topic_id=row["topic_id"],
        topic_title=row["topic_title"],
        level=row["level"],
        text=row["text"],
        created_at=row["created_at"],
    )


def create_listening_exercise(
    *,
    topic_id: str,
    topic_title: str,
    level: str,
    text: str,
    audio: bytes,
    user_id: str = "default",
    exercise_id: str | None = None,
) -> ListeningExercise:
    """Сохраняет строку упражнения и пишет mp3 в data/listening/{id}.mp3."""
    init_db()
    exercise = ListeningExercise(
        id=exercise_id or str(uuid.uuid4()),
        user_id=user_id,
        topic_id=topic_id,
        topic_title=topic_title,
        level=level,
        text=text,
        created_at=_now(),
    )
    audio_path = listening_audio_path(exercise.id)
    audio_path.write_bytes(audio)
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO listening_exercises
                (id, user_id, topic_id, topic_title, level, text, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                exercise.id,
                exercise.user_id,
                exercise.topic_id,
                exercise.topic_title,
                exercise.level,
                exercise.text,
                exercise.created_at,
            ),
        )
        conn.commit()
    return exercise


def get_listening_exercises(user_id: str = "default") -> list[ListeningExercise]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM listening_exercises
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            """,
            (user_id,),
        ).fetchall()
    return [_row_to_listening_exercise(row) for row in rows]


def get_listening_exercise(exercise_id: str) -> ListeningExercise | None:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM listening_exercises WHERE id = ?",
            (exercise_id,),
        ).fetchone()
    if row is None:
        return None
    return _row_to_listening_exercise(row)


def listening_exercise_to_dict(exercise: ListeningExercise) -> dict[str, Any]:
    return {
        "id": exercise.id,
        "user_id": exercise.user_id,
        "topic_id": exercise.topic_id,
        "topic_title": exercise.topic_title,
        "level": exercise.level,
        "text": exercise.text,
        "created_at": exercise.created_at,
    }
