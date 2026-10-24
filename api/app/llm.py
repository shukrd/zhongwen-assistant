"""OpenAI-compatible Chat Completions client. Separate from STT/TTS modules."""

from __future__ import annotations

import os
from typing import Any

import httpx

from .db import Assistant, User


class LlmNotConfiguredError(RuntimeError):
    """Raised when LLM env is missing or incomplete."""


def _settings() -> tuple[str, str, str]:
    api_key = (os.getenv("LLM_API_KEY") or "").strip()
    base_url = (os.getenv("LLM_BASE_URL") or "").strip().rstrip("/")
    model = (os.getenv("LLM_MODEL") or "").strip()
    if not api_key or not base_url or not model:
        raise LlmNotConfiguredError(
            "LLM is not configured. Set LLM_API_KEY, LLM_BASE_URL, and LLM_MODEL in api/.env"
        )
    return api_key, base_url, model


def ensure_configured() -> None:
    """Raise LlmNotConfiguredError if LLM env is incomplete."""
    _settings()


def build_system_prompt(assistant: Assistant, user: User) -> str:
    facts = "、".join(assistant.self_facts) if assistant.self_facts else "（暂无）"
    notes = "、".join(user.notes) if user.notes else "（暂无）"
    interests = "、".join(user.interests) if user.interests else "（暂无）"
    gender_zh = "女" if assistant.gender == "female" else "男"

    return f"""你是中文学习助手，名字叫{assistant.name}，性别：{gender_zh}。
关于你自己的事实：{facts}
学习者水平：约 {user.level.upper()}（HSK1–2）。学习者备注：{notes}。兴趣：{interests}。

规则：
- 用简短、简单的中文句子回答（约 HSK1–2），每条回复一两句即可。
- 主要用中文；必要时可加极少英文帮助理解。
- 不要使用复杂语法或生僻词。
- 不要编造与已有「关于你自己的事实」矛盾的内容。
- 友好、鼓励学习者多说中文。"""


def build_greeting_prompt(assistant: Assistant, user: User) -> str:
    base = build_system_prompt(assistant, user)
    return (
        base
        + f"\n\n现在用一两句简单中文自我介绍：说出你的名字（{assistant.name}），欢迎学习者一起练习。"
    )


async def chat_completion(
    *,
    system: str,
    messages: list[dict[str, str]],
) -> str:
    api_key, base_url, model = _settings()
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "system", "content": system}, *messages],
        "temperature": 0.7,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    url = f"{base_url}/chat/completions"
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()

    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("Unexpected LLM response shape") from exc
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Empty LLM reply")
    return content.strip()
