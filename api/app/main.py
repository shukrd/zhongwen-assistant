"""Thin BFF stubs for zhongwen-assistant. Provider wiring comes later."""

from __future__ import annotations

import os
from typing import Literal

from fastapi import FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(title="zhongwen-assistant", version="0.1.0")

_cors = os.getenv("CORS_ORIGINS", "http://localhost:5173")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _cors.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    message: str
    level: str = Field(default="hsk1", description="Learner level hint for the LLM prompt")
    history: list[dict[str, str]] = Field(default_factory=list)


class ChatResponse(BaseModel):
    reply: str
    pinyin: str | None = None
    level: str
    stub: Literal[True] = True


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


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/chat", response_model=ChatResponse)
def chat(body: ChatRequest) -> ChatResponse:
    return ChatResponse(
        reply=f"[stub/{body.level}] 你好！收到：{body.message}",
        pinyin=None,
        level=body.level,
    )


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
