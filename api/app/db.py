"""SQLite: single local user `default` + listening exercises."""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import os

_DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def resolve_data_dir() -> Path:
    """Local dev: api/data. Amvera: env ZH_DATA_DIR or DATA_DIR → /data."""
    raw = (os.getenv("ZH_DATA_DIR") or os.getenv("DATA_DIR") or "").strip()
    if raw:
        return Path(raw)
    return _DEFAULT_DATA_DIR


DATA_DIR = resolve_data_dir()
DB_PATH = DATA_DIR / "app.db"

Gender = Literal["female", "male"]


@dataclass
class User:
    id: str
    level: str
    notes: list[str]
    interests: list[str]
    display_name: str | None = None
    gender: Gender | None = None
    voice_id: str | None = None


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
    questions: list[dict[str, Any]] | None = None


@dataclass
class ListeningAttempt:
    """Единственная сданная попытка понимания для упражнения аудирования."""

    exercise_id: str
    speed_used_slow: bool
    play_count: int
    answers: list[int]
    wrong_count: int
    score: int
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
                interests TEXT NOT NULL DEFAULT '[]',
                gender TEXT,
                voice_id TEXT
            );

            CREATE TABLE IF NOT EXISTS listening_exercises (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL DEFAULT 'default',
                topic_id TEXT NOT NULL,
                topic_title TEXT NOT NULL,
                level TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL,
                questions_json TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_listening_exercises_user
                ON listening_exercises(user_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS listening_attempts (
                exercise_id TEXT PRIMARY KEY,
                speed_used_slow INTEGER NOT NULL DEFAULT 0,
                play_count INTEGER NOT NULL,
                answers_json TEXT NOT NULL,
                wrong_count INTEGER NOT NULL,
                score INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (exercise_id) REFERENCES listening_exercises(id)
            );
            """
        )
        _ensure_listening_questions_column(conn)
        _ensure_user_voice_columns(conn)
        conn.execute(
            """
            INSERT OR IGNORE INTO users (id, level, notes, interests)
            VALUES ('default', 'hsk1', '[]', '[]')
            """
        )
        _migrate_legacy_assistant_voice(conn)
        conn.commit()


def _ensure_listening_questions_column(conn: sqlite3.Connection) -> None:
    """Добавить questions_json к уже существующей таблице listening_exercises."""
    cols = {
        row[1]
        for row in conn.execute("PRAGMA table_info(listening_exercises)").fetchall()
    }
    if "questions_json" not in cols:
        conn.execute("ALTER TABLE listening_exercises ADD COLUMN questions_json TEXT")


def _ensure_user_voice_columns(conn: sqlite3.Connection) -> None:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "gender" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN gender TEXT")
    if "voice_id" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN voice_id TEXT")


def _migrate_legacy_assistant_voice(conn: sqlite3.Connection) -> None:
    """Copy gender/voice_id from old assistants row if user has none."""
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }
    if "assistants" not in tables:
        return
    assistant = conn.execute(
        "SELECT gender, voice_id FROM assistants WHERE id = 1"
    ).fetchone()
    if assistant is None:
        return
    user = conn.execute(
        "SELECT gender, voice_id FROM users WHERE id = 'default'"
    ).fetchone()
    if user is None:
        return
    gender = (user["gender"] or "").strip()
    voice_id = (user["voice_id"] or "").strip()
    if gender and voice_id:
        return
    conn.execute(
        """
        UPDATE users
        SET gender = COALESCE(NULLIF(TRIM(COALESCE(gender, '')), ''), ?),
            voice_id = COALESCE(NULLIF(TRIM(COALESCE(voice_id, '')), ''), ?)
        WHERE id = 'default'
        """,
        (assistant["gender"], assistant["voice_id"]),
    )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    data = json.loads(raw)
    if not isinstance(data, list):
        return []
    return [str(x) for x in data]


def _optional_str(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_gender(value: object) -> Gender | None:
    text = _optional_str(value)
    if text in ("female", "male"):
        return text
    return None


def is_onboarded(user: User) -> bool:
    return bool(user.gender and user.voice_id)


def get_user(user_id: str = "default") -> User:
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise RuntimeError(f"user {user_id!r} missing after init_db")
    keys = row.keys()
    return User(
        id=row["id"],
        display_name=row["display_name"],
        level=row["level"],
        notes=_parse_json_list(row["notes"]),
        interests=_parse_json_list(row["interests"]),
        gender=_optional_gender(row["gender"] if "gender" in keys else None),
        voice_id=_optional_str(row["voice_id"] if "voice_id" in keys else None),
    )


def complete_onboarding(
    *, gender: Gender, voice_id: str, user_id: str = "default"
) -> tuple[User, bool]:
    """Set gender/voice once. If already set, leave unchanged (created=False)."""
    init_db()
    user = get_user(user_id)
    if is_onboarded(user):
        return user, False
    with _connect() as conn:
        conn.execute(
            "UPDATE users SET gender = ?, voice_id = ? WHERE id = ?",
            (gender, voice_id, user_id),
        )
        conn.commit()
    return get_user(user_id), True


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


def user_to_dict(u: User) -> dict[str, Any]:
    return {
        "id": u.id,
        "display_name": u.display_name,
        "level": u.level,
        "notes": u.notes,
        "interests": u.interests,
        "gender": u.gender,
        "voice_id": u.voice_id,
    }


def listening_dir() -> Path:
    path = DATA_DIR / "listening"
    path.mkdir(parents=True, exist_ok=True)
    return path


def listening_audio_path(exercise_id: str) -> Path:
    return listening_dir() / f"{exercise_id}.mp3"


def _parse_questions_json(raw: str | None) -> list[dict[str, Any]] | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, list):
        return None
    return data


def _row_to_listening_exercise(row: sqlite3.Row) -> ListeningExercise:
    keys = row.keys()
    questions_raw = row["questions_json"] if "questions_json" in keys else None
    return ListeningExercise(
        id=row["id"],
        user_id=row["user_id"],
        topic_id=row["topic_id"],
        topic_title=row["topic_title"],
        level=row["level"],
        text=row["text"],
        created_at=row["created_at"],
        questions=_parse_questions_json(questions_raw),
    )


def create_listening_exercise(
    *,
    topic_id: str,
    topic_title: str,
    level: str,
    text: str,
    audio: bytes,
    questions: list[dict[str, Any]] | None = None,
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
        questions=questions,
    )
    audio_path = listening_audio_path(exercise.id)
    audio_path.write_bytes(audio)
    questions_json = json.dumps(questions, ensure_ascii=False) if questions else None
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO listening_exercises
                (id, user_id, topic_id, topic_title, level, text, created_at, questions_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                exercise.id,
                exercise.user_id,
                exercise.topic_id,
                exercise.topic_title,
                exercise.level,
                exercise.text,
                exercise.created_at,
                questions_json,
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


def _row_to_listening_attempt(row: sqlite3.Row) -> ListeningAttempt:
    answers_raw = json.loads(row["answers_json"])
    answers = [int(a) for a in answers_raw]
    return ListeningAttempt(
        exercise_id=row["exercise_id"],
        speed_used_slow=bool(row["speed_used_slow"]),
        play_count=int(row["play_count"]),
        answers=answers,
        wrong_count=int(row["wrong_count"]),
        score=int(row["score"]),
        created_at=row["created_at"],
    )


def get_listening_attempt(exercise_id: str) -> ListeningAttempt | None:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM listening_attempts WHERE exercise_id = ?",
            (exercise_id,),
        ).fetchone()
    if row is None:
        return None
    return _row_to_listening_attempt(row)


def get_listening_attempts_map(
    exercise_ids: list[str],
) -> dict[str, ListeningAttempt]:
    """Батч-загрузка попыток по id упражнений."""
    if not exercise_ids:
        return {}
    init_db()
    placeholders = ",".join("?" for _ in exercise_ids)
    with _connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM listening_attempts WHERE exercise_id IN ({placeholders})",
            tuple(exercise_ids),
        ).fetchall()
    return {row["exercise_id"]: _row_to_listening_attempt(row) for row in rows}


def create_listening_attempt(
    *,
    exercise_id: str,
    speed_used_slow: bool,
    play_count: int,
    answers: list[int],
    wrong_count: int,
    score: int,
) -> ListeningAttempt:
    """Сохраняет единственную попытку; IntegrityError при повторной сдаче."""
    init_db()
    attempt = ListeningAttempt(
        exercise_id=exercise_id,
        speed_used_slow=speed_used_slow,
        play_count=play_count,
        answers=list(answers),
        wrong_count=wrong_count,
        score=score,
        created_at=_now(),
    )
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO listening_attempts
                (exercise_id, speed_used_slow, play_count, answers_json,
                 wrong_count, score, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attempt.exercise_id,
                1 if attempt.speed_used_slow else 0,
                attempt.play_count,
                json.dumps(attempt.answers),
                attempt.wrong_count,
                attempt.score,
                attempt.created_at,
            ),
        )
        conn.commit()
    return attempt


def listening_attempt_to_dict(attempt: ListeningAttempt) -> dict[str, Any]:
    return {
        "score": attempt.score,
        "wrong_count": attempt.wrong_count,
        "play_count": attempt.play_count,
        "speed_used_slow": attempt.speed_used_slow,
        "answers": list(attempt.answers),
        "created_at": attempt.created_at,
    }


def listening_exercise_to_dict(
    exercise: ListeningExercise,
    *,
    attempt: ListeningAttempt | None = None,
) -> dict[str, Any]:
    """Словарь упражнения; questions с answer_index (фильтрация ключей — на уровне API)."""
    return {
        "id": exercise.id,
        "user_id": exercise.user_id,
        "topic_id": exercise.topic_id,
        "topic_title": exercise.topic_title,
        "level": exercise.level,
        "text": exercise.text,
        "created_at": exercise.created_at,
        "questions": list(exercise.questions or []),
        "attempt": listening_attempt_to_dict(attempt) if attempt else None,
    }
