"""Thin BFF for zhongwen-assistant: listening trainer + TTS."""

from __future__ import annotations

import os
import sqlite3
from contextlib import asynccontextmanager
from typing import Any, Literal

from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from httpx import HTTPError
from pydantic import BaseModel, Field

from . import db
from . import env_quota
from . import learning
from . import listening
from . import llm
from . import tts
from .onboarding import pick_voice_id

# Load api/.env when present (keys never live in web/).
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="zhongwen-assistant", version="0.6.0", lifespan=lifespan)

_cors = os.getenv("CORS_ORIGINS", "http://localhost:5173")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _cors.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class OnboardingRequest(BaseModel):
    gender: Literal["female", "male"]


class OnboardingResponse(BaseModel):
    user: dict[str, Any]
    created: bool


class MeResponse(BaseModel):
    user: dict[str, Any]
    needs_onboarding: bool


class UpdateMeRequest(BaseModel):
    level: Literal["hsk1", "hsk2", "hsk3"] = Field(
        description="Learner HSK band stored on user.level"
    )


class TtsRequest(BaseModel):
    text: str
    voice_id: str | None = Field(
        default=None,
        description="Profile voice_id (e.g. zh-CN-female-1). Defaults to user.voice_id.",
    )
    voice: str | None = Field(
        default=None,
        description="Optional provider voice override (e.g. nova). Prefer voice_id.",
    )


class ListeningTopic(BaseModel):
    """Тема из статического каталога аудирования."""

    id: str
    title: str


class ListeningTopicsResponse(BaseModel):
    """Ответ со списком тем аудирования."""

    topics: list[ListeningTopic]


class ListeningQuestionOut(BaseModel):
    """Вопрос MCQ; answer_index только после сдачи попытки."""

    prompt: str
    choices: list[str]
    answer_index: int | None = None


class ListeningAttemptResponse(BaseModel):
    """Сданная попытка понимания."""

    score: int
    wrong_count: int
    play_count: int
    speed_used_slow: bool
    answers: list[int]
    created_at: str


class ListeningExerciseResponse(BaseModel):
    """Метаданные упражнения аудирования (без аудио)."""

    id: str
    user_id: str
    topic_id: str
    topic_title: str
    level: str
    text: str
    created_at: str
    questions: list[ListeningQuestionOut] = Field(default_factory=list)
    attempt: ListeningAttemptResponse | None = None


class ListeningListResponse(BaseModel):
    """История упражнений аудирования."""

    items: list[ListeningExerciseResponse]


class CreateListeningRequest(BaseModel):
    """Создание упражнения аудирования по теме из каталога."""

    topic_id: str = Field(..., description="Id темы из GET /listening/topics.")


class SubmitListeningAttemptRequest(BaseModel):
    """Сдача ответов и метрик прослушивания."""

    speed_used_slow: bool = Field(
        ..., description="True, если в попытке включали скорость 0.9."
    )
    play_count: int = Field(..., ge=0, description="Число запусков воспроизведения.")
    answers: list[int] = Field(
        ...,
        min_length=3,
        max_length=3,
        description="Индексы выбранных вариантов (0–2) для трёх вопросов.",
    )


def _tts_http_error(exc: Exception) -> HTTPException:
    return HTTPException(status_code=502, detail=f"TTS request failed: {exc}")


def _require_onboarded_user() -> db.User:
    user = db.get_user()
    if not db.is_onboarded(user):
        raise HTTPException(
            status_code=400,
            detail="Onboarding required. POST /onboarding with gender first.",
        )
    return user


def _me_response() -> MeResponse:
    user = db.get_user()
    return MeResponse(
        user=db.user_to_dict(user),
        needs_onboarding=not db.is_onboarded(user),
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/listening/topics", response_model=ListeningTopicsResponse)
def listening_topics() -> ListeningTopicsResponse:
    """Статический каталог тем для режима аудирования (без LLM)."""
    return ListeningTopicsResponse.model_validate(listening.topics_payload())


def _listening_exercise_response(
    exercise: db.ListeningExercise,
    *,
    attempt: db.ListeningAttempt | None = None,
) -> ListeningExerciseResponse:
    """Собрать ответ: ключи вопросов только после сдачи."""
    include_answers = attempt is not None
    questions = listening.questions_for_client(
        exercise.questions or [], include_answers=include_answers
    )
    payload = db.listening_exercise_to_dict(exercise, attempt=attempt)
    payload["questions"] = questions
    return ListeningExerciseResponse.model_validate(payload)


@app.post("/listening", response_model=ListeningExerciseResponse)
async def create_listening_exercise(
    body: CreateListeningRequest,
) -> ListeningExerciseResponse:
    """Сгенерировать рассказ + MCQ (LLM) → озвучить (TTS) → сохранить."""
    topic_id = (body.topic_id or "").strip()
    if not topic_id:
        raise HTTPException(status_code=400, detail="Пустой topic_id")
    topic = listening.get_topic(topic_id)
    if topic is None:
        raise HTTPException(
            status_code=400, detail=f"Неизвестный topic_id: {topic_id}"
        )

    user = _require_onboarded_user()
    level = learning.normalize_level(user.level)
    voice_id = user.voice_id
    if not voice_id:
        raise HTTPException(
            status_code=400,
            detail="Onboarding required. POST /onboarding with gender first.",
        )

    try:
        env_quota.ensure_listening_generation_allowed(user_id=user.id)
    except env_quota.ListeningQuotaExceeded as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc

    try:
        llm.ensure_configured()
    except llm.LlmNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        tts.ensure_configured()
    except tts.TtsNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    try:
        generated = await llm.generate_listening_story(
            level=level, topic_title=topic["title"]
        )
    except llm.LlmNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except HTTPError as exc:
        raise HTTPException(
            status_code=502, detail=f"Запрос к LLM не удался: {exc}"
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Запрос к LLM не удался: {exc}"
        ) from exc

    text = (generated.get("text") or "").strip()
    questions = generated.get("questions") or []
    if not text:
        raise HTTPException(
            status_code=502, detail="Пустой рассказ аудирования от LLM"
        )
    if len(questions) != 3:
        raise HTTPException(
            status_code=502, detail="LLM не вернул 3 вопроса аудирования"
        )

    try:
        audio_result = await tts.synthesize(text=text, voice_id=voice_id)
    except tts.TtsNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPError as exc:
        raise HTTPException(
            status_code=502, detail=f"Запрос к TTS не удался: {exc}"
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502, detail=f"Запрос к TTS не удался: {exc}"
        ) from exc

    exercise = db.create_listening_exercise(
        topic_id=topic["id"],
        topic_title=topic["title"],
        level=level,
        text=text,
        questions=questions,
        audio=audio_result.audio,
    )
    return _listening_exercise_response(exercise)


@app.get("/listening", response_model=ListeningListResponse)
def listening_exercises() -> ListeningListResponse:
    """История сохранённых упражнений аудирования (сначала новые)."""
    exercises = db.get_listening_exercises()
    attempts = db.get_listening_attempts_map([e.id for e in exercises])
    items = [
        _listening_exercise_response(e, attempt=attempts.get(e.id))
        for e in exercises
    ]
    return ListeningListResponse(items=items)


@app.get("/listening/{exercise_id}", response_model=ListeningExerciseResponse)
def get_listening_exercise(exercise_id: str) -> ListeningExerciseResponse:
    exercise = db.get_listening_exercise(exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Упражнение аудирования не найдено")
    attempt = db.get_listening_attempt(exercise_id)
    return _listening_exercise_response(exercise, attempt=attempt)


@app.post(
    "/listening/{exercise_id}/attempt",
    response_model=ListeningExerciseResponse,
)
def submit_listening_attempt(
    exercise_id: str,
    body: SubmitListeningAttemptRequest,
) -> ListeningExerciseResponse:
    """Сдать ответы: одна попытка на упражнение, сервер считает score."""
    exercise = db.get_listening_exercise(exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Упражнение аудирования не найдено")
    if db.get_listening_attempt(exercise_id) is not None:
        raise HTTPException(status_code=409, detail="Попытка уже сдана")

    questions = exercise.questions or []
    if len(questions) != 3:
        raise HTTPException(
            status_code=400, detail="У упражнения нет вопросов для оценки"
        )

    answers = list(body.answers)
    if any(a not in (0, 1, 2) for a in answers):
        raise HTTPException(
            status_code=400, detail="Каждый ответ должен быть 0, 1 или 2"
        )

    try:
        wrong_count = listening.count_wrong_answers(questions, answers)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    score = listening.compute_score(
        speed_used_slow=body.speed_used_slow,
        play_count=body.play_count,
        wrong_count=wrong_count,
    )

    try:
        attempt = db.create_listening_attempt(
            exercise_id=exercise.id,
            speed_used_slow=body.speed_used_slow,
            play_count=body.play_count,
            answers=answers,
            wrong_count=wrong_count,
            score=score,
        )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Попытка уже сдана") from exc

    return _listening_exercise_response(exercise, attempt=attempt)


@app.get(
    "/listening/{exercise_id}/audio",
    responses={
        200: {
            "content": {"audio/mpeg": {}},
            "description": "Сохранённый MP3 упражнения аудирования.",
        }
    },
)
def get_listening_audio(exercise_id: str) -> Response:
    exercise = db.get_listening_exercise(exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Упражнение аудирования не найдено")
    audio_path = db.listening_audio_path(exercise.id)
    if not audio_path.is_file():
        raise HTTPException(status_code=404, detail="Аудиофайл упражнения аудирования не найден")
    return Response(
        content=audio_path.read_bytes(),
        media_type="audio/mpeg",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/me", response_model=MeResponse)
def me() -> MeResponse:
    return _me_response()


@app.patch("/me", response_model=MeResponse)
def update_me(body: UpdateMeRequest) -> MeResponse:
    """Update learner profile fields (currently: HSK level). Single local user."""
    level = learning.normalize_level(body.level)
    db.update_user_level(level)
    return _me_response()


@app.post("/onboarding", response_model=OnboardingResponse)
def onboarding(body: OnboardingRequest) -> OnboardingResponse:
    voice_id = pick_voice_id(body.gender)
    user, created = db.complete_onboarding(gender=body.gender, voice_id=voice_id)
    return OnboardingResponse(user=db.user_to_dict(user), created=created)


@app.post(
    "/tts",
    responses={
        200: {
            "content": {"audio/mpeg": {}},
            "description": "MP3 (or other audio/*) binary. "
            "Headers: X-Voice-Id, X-Provider-Voice.",
        }
    },
)
async def synthesize_speech(body: TtsRequest) -> Response:
    """Synthesize speech. Thin BFF; listening uses stored mp3 from POST /listening."""
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="text is empty")

    voice_id = (body.voice_id or "").strip() or None
    voice = (body.voice or "").strip() or None
    if voice_id is None and voice is None:
        user = db.get_user()
        if not user.voice_id:
            raise HTTPException(
                status_code=400,
                detail="voice_id required when no voice profile exists",
            )
        voice_id = user.voice_id

    try:
        result = await tts.synthesize(text=text, voice_id=voice_id, voice=voice)
    except tts.TtsNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPError as exc:
        raise _tts_http_error(exc) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return Response(
        content=result.audio,
        media_type=result.media_type,
        headers={
            "X-Voice-Id": result.voice_id,
            "X-Provider-Voice": result.provider_voice,
            "Cache-Control": "no-store",
        },
    )


def _static_dir() -> Path | None:
    """Amvera/Docker set STATIC_DIR; local dev uses Vite on :5173 without this mount."""
    raw = (os.getenv("STATIC_DIR") or "").strip()
    if not raw:
        return None
    path = Path(raw)
    return path if path.is_dir() else None


_static_root = _static_dir()
if _static_root is not None:
    # SPA + PWA assets; API routes registered above take precedence.
    app.mount(
        "/",
        StaticFiles(directory=_static_root, html=True),
        name="frontend",
    )
