"""Thin BFF for zhongwen-assistant. Stage 1: onboarding + text LLM chat."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from httpx import HTTPError
from pydantic import BaseModel, Field

from . import db
from . import llm
from .onboarding import pick_name, pick_voice_id

# Load api/.env when present (keys never live in web/).
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="zhongwen-assistant", version="0.1.0", lifespan=lifespan)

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


class ChatRequest(BaseModel):
    message: str
    level: str | None = Field(
        default=None, description="Optional override; defaults to user profile level"
    )
    history: list[dict[str, str]] = Field(default_factory=list)


class ChatResponse(BaseModel):
    reply: str
    pinyin: str | None = None
    level: str


class SttResponse(BaseModel):
    text: str
    stub: Literal[True] = True


class TtsRequest(BaseModel):
    text: str
    voice: str = "zh-CN"


class TtsResponse(BaseModel):
    text: str
    voice: str
    audio_url: str | None = None
    note: str
    stub: Literal[True] = True


def _llm_http_error(exc: Exception) -> HTTPException:
    return HTTPException(status_code=502, detail=f"LLM request failed: {exc}")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/me", response_model=MeResponse)
def me() -> MeResponse:
    assistant = db.get_assistant()
    user = db.get_user()
    return MeResponse(
        assistant=db.assistant_to_dict(assistant) if assistant else None,
        user=db.user_to_dict(user),
        needs_onboarding=assistant is None,
    )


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


@app.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest) -> ChatResponse:
    assistant = db.get_assistant()
    if assistant is None:
        raise HTTPException(
            status_code=400,
            detail="Onboarding required. POST /onboarding with gender first.",
        )
    user = db.get_user()
    level = body.level or user.level
    system = llm.build_system_prompt(assistant, user)

    history: list[dict[str, str]] = []
    for item in body.history[-20:]:
        role = item.get("role")
        content = item.get("content")
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            history.append({"role": role, "content": content.strip()})
    history.append({"role": "user", "content": body.message.strip()})

    try:
        reply = await llm.chat_completion(system=system, messages=history)
    except llm.LlmNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except HTTPError as exc:
        raise _llm_http_error(exc) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return ChatResponse(reply=reply, pinyin=None, level=level)


@app.post("/stt", response_model=SttResponse)
async def stt(audio: UploadFile = File(...)) -> SttResponse:
    _ = await audio.read()
    name = audio.filename or "audio"
    return SttResponse(text=f"[stub stt] received {name}")


@app.post("/tts", response_model=TtsResponse)
def tts(body: TtsRequest) -> TtsResponse:
    return TtsResponse(
        text=body.text,
        voice=body.voice,
        audio_url=None,
        note="Stub: no audio generated yet",
    )
