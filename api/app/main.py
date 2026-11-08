"""Thin BFF for zhongwen-assistant. Stage 5: learning polish + voice + memory."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from httpx import HTTPError
from pydantic import BaseModel, Field

from . import db
from . import learning
from . import listening
from . import llm
from . import stt
from . import tts
from .onboarding import pick_name, pick_voice_id

# Load api/.env when present (keys never live in web/).
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="zhongwen-assistant", version="0.5.0", lifespan=lifespan)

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
    assistant: dict[str, Any]
    user: dict[str, Any]
    greeting: str | None = None
    created: bool


class MeResponse(BaseModel):
    assistant: dict[str, Any] | None
    user: dict[str, Any]
    needs_onboarding: bool
    active_session: dict[str, Any] | None = None


class UpdateMeRequest(BaseModel):
    level: Literal["hsk1", "hsk2", "hsk3"] = Field(
        description="Learner HSK band stored on user.level"
    )


class CreateSessionRequest(BaseModel):
    seed_messages: list[dict[str, str]] = Field(
        default_factory=list,
        description="Optional opening messages (e.g. greeting) when creating a new session",
    )


class CreateSessionResponse(BaseModel):
    session: dict[str, Any]
    created: bool
    note: str = (
        "If an open session already exists, it is returned (created=false) "
        "instead of opening a second one."
    )


class ChatRequest(BaseModel):
    session_id: str
    message: str
    level: str | None = Field(
        default=None, description="Optional override; defaults to user profile level"
    )


class ChatSegment(BaseModel):
    text: str
    pinyin: str | None = None
    highlight: bool = False


class ChatResponse(BaseModel):
    reply: str
    pinyin: str | None = None
    segments: list[ChatSegment] | None = None
    level: str
    session_id: str


class EndSessionResponse(BaseModel):
    session: dict[str, Any]
    assistant: dict[str, Any]
    user: dict[str, Any]
    added: dict[str, list[str]]


class SttResponse(BaseModel):
    text: str
    raw_text: str | None = None


class TtsRequest(BaseModel):
    text: str
    voice_id: str | None = Field(
        default=None,
        description="Profile voice_id (e.g. zh-CN-female-1). Defaults to assistant.voice_id.",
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


class ListeningExerciseResponse(BaseModel):
    """Метаданные сохранённого упражнения аудирования (без аудио)."""

    id: str
    user_id: str
    topic_id: str
    topic_title: str
    level: str
    text: str
    created_at: str


class ListeningListResponse(BaseModel):
    """История упражнений аудирования."""

    items: list[ListeningExerciseResponse]


class CreateListeningRequest(BaseModel):
    """Создание упражнения аудирования по теме из каталога."""

    topic_id: str = Field(..., description="Id темы из GET /listening/topics.")


def _llm_http_error(exc: Exception) -> HTTPException:
    return HTTPException(status_code=502, detail=f"LLM request failed: {exc}")


def _tts_http_error(exc: Exception) -> HTTPException:
    return HTTPException(status_code=502, detail=f"TTS request failed: {exc}")


def _stt_http_error(exc: Exception) -> HTTPException:
    return HTTPException(status_code=502, detail=f"STT request failed: {exc}")


def _build_stt_whisper_prompt(
    history: list[dict[str, str]], level: str
) -> str | None:
    """Short context + HSK vocab bias for Whisper-compatible ``prompt``."""
    chunks: list[str] = []
    for m in history[-8:]:
        content = (m.get("content") or "").strip()
        if content:
            chunks.append(content)
    known = sorted(learning.known_words_for_level(level))
    vocab = " ".join(known[:50])
    parts: list[str] = []
    if chunks:
        parts.append("。".join(chunks))
    if vocab:
        parts.append(vocab)
    if not parts:
        return None
    return " ".join(parts)[:400]


def _require_assistant() -> db.Assistant:
    assistant = db.get_assistant()
    if assistant is None:
        raise HTTPException(
            status_code=400,
            detail="Onboarding required. POST /onboarding with gender first.",
        )
    return assistant


def _active_session_payload() -> dict[str, Any] | None:
    session = db.get_open_session()
    if session is None:
        return None
    return db.session_to_dict(session, include_messages=True)


def _me_response() -> MeResponse:
    assistant = db.get_assistant()
    user = db.get_user()
    return MeResponse(
        assistant=db.assistant_to_dict(assistant) if assistant else None,
        user=db.user_to_dict(user),
        needs_onboarding=assistant is None,
        active_session=_active_session_payload(),
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/listening/topics", response_model=ListeningTopicsResponse)
def listening_topics() -> ListeningTopicsResponse:
    """Статический каталог тем для режима аудирования (без LLM)."""
    return ListeningTopicsResponse.model_validate(listening.topics_payload())


@app.post("/listening", response_model=ListeningExerciseResponse)
async def create_listening_exercise(
    body: CreateListeningRequest,
) -> ListeningExerciseResponse:
    """Сгенерировать рассказ (LLM) → озвучить (TTS) → сохранить упражнение + mp3."""
    topic_id = (body.topic_id or "").strip()
    if not topic_id:
        raise HTTPException(status_code=400, detail="Пустой topic_id")
    topic = listening.get_topic(topic_id)
    if topic is None:
        raise HTTPException(
            status_code=400, detail=f"Неизвестный topic_id: {topic_id}"
        )

    assistant = _require_assistant()
    user = db.get_user()
    level = learning.normalize_level(user.level)

    try:
        llm.ensure_configured()
    except llm.LlmNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        tts.ensure_configured()
    except tts.TtsNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    try:
        text = await llm.generate_listening_story(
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

    text = (text or "").strip()
    if not text:
        raise HTTPException(
            status_code=502, detail="Пустой рассказ аудирования от LLM"
        )

    try:
        audio_result = await tts.synthesize(text=text, voice_id=assistant.voice_id)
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
        audio=audio_result.audio,
    )
    return ListeningExerciseResponse.model_validate(
        db.listening_exercise_to_dict(exercise)
    )


@app.get("/listening", response_model=ListeningListResponse)
def listening_exercises() -> ListeningListResponse:
    """История сохранённых упражнений аудирования (сначала новые)."""
    items = [
        ListeningExerciseResponse.model_validate(db.listening_exercise_to_dict(e))
        for e in db.get_listening_exercises()
    ]
    return ListeningListResponse(items=items)


@app.get("/listening/{exercise_id}", response_model=ListeningExerciseResponse)
def get_listening_exercise(exercise_id: str) -> ListeningExerciseResponse:
    exercise = db.get_listening_exercise(exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Упражнение аудирования не найдено")
    return ListeningExerciseResponse.model_validate(
        db.listening_exercise_to_dict(exercise)
    )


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
async def onboarding(body: OnboardingRequest) -> OnboardingResponse:
    user = db.get_user()
    existing = db.get_assistant()
    if existing is not None:
        return OnboardingResponse(
            assistant=db.assistant_to_dict(existing),
            user=db.user_to_dict(user),
            greeting=None,
            created=False,
        )

    try:
        llm.ensure_configured()
    except llm.LlmNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    name = pick_name(body.gender)
    voice_id = pick_voice_id(body.gender)
    assistant = db.create_assistant(gender=body.gender, name=name, voice_id=voice_id)
    fallback = f"你好！我叫{assistant.name}。我们一起学中文吧！"

    try:
        system = llm.build_greeting_prompt(assistant, user)
        greeting = await llm.chat_completion(
            system=system,
            messages=[{"role": "user", "content": "请自我介绍一下。"}],
        )
    except Exception:
        greeting = fallback

    return OnboardingResponse(
        assistant=db.assistant_to_dict(assistant),
        user=db.user_to_dict(user),
        greeting=greeting,
        created=True,
    )


@app.post("/sessions", response_model=CreateSessionResponse)
def create_session(
    body: CreateSessionRequest = Body(default_factory=CreateSessionRequest),
) -> CreateSessionResponse:
    """Create an open session, or return the existing open one.

    Policy: at most one open session per user. If one exists, return it
    (created=false) — do not 409. Seed messages apply only when creating new.
    """
    _require_assistant()
    existing = db.get_open_session()
    if existing is not None:
        return CreateSessionResponse(
            session=db.session_to_dict(existing, include_messages=True),
            created=False,
        )

    session = db.create_session()
    for item in body.seed_messages:
        role = item.get("role")
        content = (item.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            db.add_message(session.id, role, content)

    return CreateSessionResponse(
        session=db.session_to_dict(session, include_messages=True),
        created=True,
    )


@app.post("/sessions/{session_id}/end", response_model=EndSessionResponse)
async def end_session(session_id: str) -> EndSessionResponse:
    assistant = _require_assistant()
    session = db.get_session(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.ended_at is not None:
        raise HTTPException(status_code=409, detail="Session already ended")

    msgs = db.get_session_messages(session_id)
    transcript = [{"role": m.role, "content": m.content} for m in msgs]

    try:
        extracted = await llm.extract_session_facts(transcript)
    except llm.LlmNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except HTTPError as exc:
        raise _llm_http_error(exc) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    user = db.get_user()
    new_notes, added_notes = db.merge_string_list(user.notes, extracted.user_notes)
    new_interests, added_interests = db.merge_string_list(
        user.interests, extracted.user_interests
    )
    new_facts, added_facts = db.merge_string_list(
        assistant.self_facts, extracted.assistant_self_facts
    )

    set_display = False
    display_name = user.display_name
    if extracted.user_display_name and not user.display_name:
        display_name = extracted.user_display_name
        set_display = True

    user = db.update_user_profile(
        notes=new_notes,
        interests=new_interests,
        display_name=display_name,
        set_display_name=set_display,
    )
    assistant = db.update_assistant_self_facts(new_facts)
    session = db.end_session(session_id)

    return EndSessionResponse(
        session=db.session_to_dict(session),
        assistant=db.assistant_to_dict(assistant),
        user=db.user_to_dict(user),
        added={
            "user_notes": added_notes,
            "user_interests": added_interests,
            "assistant_self_facts": added_facts,
        },
    )


@app.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest) -> ChatResponse:
    assistant = _require_assistant()
    session = db.get_session(body.session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.ended_at is not None:
        raise HTTPException(status_code=409, detail="Session already ended")

    user = db.get_user()
    # Learning UX + prompt use persisted profile level (PATCH /me).
    # body.level is accepted for backward compat but does not change the profile.
    level = learning.normalize_level(user.level)
    message = body.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="message is empty")

    db.add_message(session.id, "user", message)

    stored = db.get_session_messages(session.id)
    history = [
        {"role": m.role, "content": m.content}
        for m in stored
        if m.role in ("user", "assistant")
    ]
    # Keep prompt bounded; DB still has full session history for extract.
    history = history[-40:]
    system = llm.build_system_prompt(assistant, user)

    try:
        reply = await llm.chat_completion(system=system, messages=history)
    except llm.LlmNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except HTTPError as exc:
        raise _llm_http_error(exc) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    db.add_message(session.id, "assistant", reply)

    pinyin, raw_segments = learning.safe_annotate(reply, level)
    segments: list[ChatSegment] | None = None
    if raw_segments is not None:
        segments = [ChatSegment.model_validate(s) for s in raw_segments]

    return ChatResponse(
        reply=reply,
        pinyin=pinyin,
        segments=segments,
        level=level,
        session_id=session.id,
    )


@app.post("/stt", response_model=SttResponse)
async def speech_to_text(
    audio: UploadFile = File(...),
    session_id: str | None = Form(None),
) -> SttResponse:
    """Transcribe uploaded audio. Client sends resulting text to /chat (thin BFF).

    Optional ``session_id``: Whisper prompt from history + LLM correction
    (pinyin + dialogue context). Success: { "text", "raw_text" }.
    Empty/broken file → 400; missing STT_* → 503.
    Does not write to the session or call /chat.
    """
    data = await audio.read()
    content_type = audio.content_type
    filename = audio.filename

    whisper_prompt: str | None = None
    history: list[dict[str, str]] = []
    level = "hsk1"
    can_correct = False

    sid = (session_id or "").strip() or None
    if sid:
        session = db.get_session(sid)
        if session is not None:
            msgs = db.get_session_messages(sid)
            history = [
                {"role": m.role, "content": m.content}
                for m in msgs
                if m.role in ("user", "assistant")
            ][-12:]
            user = db.get_user()
            level = learning.normalize_level(user.level)
            whisper_prompt = _build_stt_whisper_prompt(history, level)
            can_correct = True

    try:
        raw_text = await stt.transcribe(
            audio=data,
            filename=filename,
            content_type=content_type,
            language="zh",
            prompt=whisper_prompt,
        )
    except stt.SttNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except stt.SttBadAudioError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPError as exc:
        raise _stt_http_error(exc) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    text = raw_text
    if can_correct:
        try:
            py = learning.pinyin_line(raw_text) or ""
            corrected = await llm.correct_stt_transcript(
                raw_text=raw_text,
                pinyin=py,
                history=history,
                level=level,
            )
            # Drop rewrites that change too much — keep raw ASR instead.
            if corrected.strip() and llm.stt_correction_acceptable(
                raw_text, corrected
            ):
                text = corrected.strip()
        except llm.LlmNotConfiguredError:
            pass
        except Exception:
            # Keep raw STT on correction failure — chat path must stay usable.
            pass

    return SttResponse(text=text, raw_text=raw_text)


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
    """Synthesize speech. Client plays audio after assistant reply (thin BFF).

    Contract: success body is raw audio bytes (Content-Type: audio/*),
    not JSON. Empty text → 400; missing TTS_* → 503.
    """
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="text is empty")

    voice_id = (body.voice_id or "").strip() or None
    voice = (body.voice or "").strip() or None
    if voice_id is None and voice is None:
        assistant = db.get_assistant()
        if assistant is None:
            raise HTTPException(
                status_code=400,
                detail="voice_id required when no assistant profile exists",
            )
        voice_id = assistant.voice_id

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
