"""OpenAI-compatible Chat Completions client. Separate from STT/TTS modules."""

from __future__ import annotations

import json
import math
import os
import re
from typing import Any

import httpx

from .db import Assistant, User


class LlmNotConfiguredError(RuntimeError):
    """Raised when LLM env is missing or incomplete."""


class ExtractedFacts(dict):
    """Typed view of extract JSON; also usable as a plain dict."""

    @property
    def user_notes(self) -> list[str]:
        return list(self.get("user_notes") or [])

    @property
    def user_interests(self) -> list[str]:
        return list(self.get("user_interests") or [])

    @property
    def assistant_self_facts(self) -> list[str]:
        return list(self.get("assistant_self_facts") or [])

    @property
    def user_display_name(self) -> str | None:
        value = self.get("user_display_name")
        if isinstance(value, str) and value.strip():
            return value.strip()
        return None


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


def _level_guidance(level: str) -> str:
    key = (level or "hsk1").strip().lower()
    if key == "hsk3":
        return "用清晰、自然的中文（约 HSK1–3），仍保持简短，每条一两句。"
    if key == "hsk2":
        return "用简单中文（约 HSK1–2），可稍长一点，每条一两句。"
    return "只用最简单的词和短句（约 HSK1），每条回复一两句即可。"


def build_system_prompt(assistant: Assistant, user: User) -> str:
    facts = "、".join(assistant.self_facts) if assistant.self_facts else "（暂无）"
    notes = "、".join(user.notes) if user.notes else "（暂无）"
    interests = "、".join(user.interests) if user.interests else "（暂无）"
    gender_zh = "女" if assistant.gender == "female" else "男"
    learner = user.display_name or "学习者"
    level_label = (user.level or "hsk1").upper()
    level_rule = _level_guidance(user.level)

    return f"""你是中文学习助手，名字叫{assistant.name}，性别：{gender_zh}。
关于你自己的事实：{facts}
学习者（{learner}）水平：约 {level_label}。学习者备注：{notes}。兴趣：{interests}。

规则：
- {level_rule}
- 主要用中文；必要时可加极少英文帮助理解。
- 不要使用复杂语法或生僻词（超出学习者水平）。
- 不要编造与已有「关于你自己的事实」矛盾的内容。
- 若已知学习者备注或兴趣，可自然地提及，表示你记得。
- 友好、鼓励学习者多说中文。"""


def build_greeting_prompt(assistant: Assistant, user: User) -> str:
    base = build_system_prompt(assistant, user)
    return (
        base
        + f"\n\n现在用一两句简单中文自我介绍：说出你的名字（{assistant.name}），欢迎学习者一起练习。"
    )


def build_extract_prompt() -> str:
    return """你是信息抽取助手。根据中文学习对话，提取稳定、可复用的事实。
只提取对话中明确出现的信息，不要编造，不要猜测。
用简短中文短语写出事实（同一语言，保持一致）。

只返回一个 JSON 对象，不要其它文字、不要 markdown：
{
  "user_notes": [],
  "user_interests": [],
  "user_display_name": null,
  "assistant_self_facts": []
}

字段说明：
- user_notes：关于学习者的稳定信息（城市、职业、家庭、水平等）
- user_interests：兴趣爱好
- user_display_name：学习者姓名（仅当明确说出），否则 null
- assistant_self_facts：助手在对话中关于自己的稳定设定（喜好、习惯等）

若没有新事实，对应数组为空，user_display_name 为 null。"""


def _format_transcript(messages: list[dict[str, str]]) -> str:
    lines: list[str] = []
    for m in messages:
        role = m.get("role", "")
        content = (m.get("content") or "").strip()
        if not content:
            continue
        label = "学习者" if role == "user" else "助手" if role == "assistant" else role
        lines.append(f"{label}: {content}")
    return "\n".join(lines) if lines else "（空对话）"


def parse_extracted_facts(raw: str) -> ExtractedFacts:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            raise RuntimeError("LLM extract did not return JSON") from None
        data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise RuntimeError("LLM extract JSON must be an object")

    def as_str_list(key: str) -> list[str]:
        value = data.get(key) or []
        if not isinstance(value, list):
            return []
        out: list[str] = []
        for item in value:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
        return out

    display = data.get("user_display_name")
    if display is not None and not isinstance(display, str):
        display = None

    return ExtractedFacts(
        user_notes=as_str_list("user_notes"),
        user_interests=as_str_list("user_interests"),
        assistant_self_facts=as_str_list("assistant_self_facts"),
        user_display_name=display.strip() if isinstance(display, str) and display.strip() else None,
    )


async def chat_completion(
    *,
    system: str,
    messages: list[dict[str, str]],
    temperature: float = 0.7,
) -> str:
    api_key, base_url, model = _settings()
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "system", "content": system}, *messages],
        "temperature": temperature,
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


async def extract_session_facts(
    messages: list[dict[str, str]],
) -> ExtractedFacts:
    """LLM fact distillation for end-of-session. Same LLM module, separate prompt."""
    transcript = _format_transcript(messages)
    raw = await chat_completion(
        system=build_extract_prompt(),
        messages=[
            {
                "role": "user",
                "content": f"请从以下对话提取事实：\n\n{transcript}",
            }
        ],
        temperature=0.2,
    )
    return parse_extracted_facts(raw)


def build_stt_correct_prompt(level: str) -> str:
    """System prompt for fixing Chinese ASR errors using pinyin + dialogue context."""
    level_label = (level or "hsk1").strip().lower()
    if level_label not in ("hsk1", "hsk2", "hsk3"):
        level_label = "hsk1"
    return f"""你是中文语音识别纠错助手。学习者水平约 {level_label.upper()}。

任务：根据对话上下文和拼音，修正 ASR（语音识别）可能的错字/同音错误。
规则：
- 优先保留与「拼音参考」相近的发音（同音/近音字）。
- 结合对话上下文，选择最可能的原意。
- 优先使用学习者水平内的常用词。
- 只做少量同音/近音字替换；不要改写整句、不要扩写、不要润色。
- 改动应尽量少，长度接近原文。
- 若原文已经合理，原样返回。
- 只输出修正后的中文原文，不要解释、不要引号、不要 markdown。"""


def _strip_stt_correction(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:\w+)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    # Drop wrapping quotes if the model added them.
    if len(text) >= 2 and text[0] in "\"'「『" and text[-1] in "\"'」』":
        text = text[1:-1].strip()
    return text


def char_edit_distance(a: str, b: str) -> int:
    """Unicode code-point Levenshtein distance (suitable for Chinese characters)."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    # Ensure b is the shorter row to save memory.
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            ins = curr[j - 1] + 1
            delete = prev[j] + 1
            sub = prev[j - 1] + (0 if ca == cb else 1)
            curr.append(min(ins, delete, sub))
        prev = curr
    return prev[-1]


def stt_correction_acceptable(raw: str, corrected: str) -> bool:
    """Reject corrections that rewrite too much of the ASR text.

    Accept if char edit distance <= max(2, ceil(0.35 * len(raw)))
    and absolute length delta <= 3.
    """
    raw_s = (raw or "").strip()
    corr_s = (corrected or "").strip()
    if not corr_s:
        return False
    if raw_s == corr_s:
        return True
    if abs(len(corr_s) - len(raw_s)) > 3:
        return False
    limit = max(2, math.ceil(len(raw_s) * 0.35))
    return char_edit_distance(raw_s, corr_s) <= limit


async def correct_stt_transcript(
    *,
    raw_text: str,
    pinyin: str,
    history: list[dict[str, str]],
    level: str,
) -> str:
    """Rewrite ASR text using dialogue context + pinyin. Same LLM module, separate prompt."""
    raw = (raw_text or "").strip()
    if not raw:
        return raw
    transcript = _format_transcript(history[-12:] if history else [])
    py = (pinyin or "").strip() or "（无）"
    user_content = (
        f"对话上下文：\n{transcript}\n\n"
        f"语音识别原文：{raw}\n"
        f"拼音参考：{py}\n\n"
        "请输出最可能的正确中文（仅原文，不要解释）："
    )
    corrected = await chat_completion(
        system=build_stt_correct_prompt(level),
        messages=[{"role": "user", "content": user_content}],
        temperature=0.2,
    )
    return _strip_stt_correction(corrected) or raw


def build_listening_story_prompt(*, level: str, topic_title: str) -> str:
    """Системный промпт короткого рассказа для аудирования на уровне HSK ученика."""
    level_label = (level or "hsk1").strip().lower()
    if level_label not in ("hsk1", "hsk2", "hsk3"):
        level_label = "hsk1"
    level_rule = _level_guidance(level_label)
    title = (topic_title or "").strip() or "日常生活"
    return f"""你是中文听力练习写作者。学习者水平约 {level_label.upper()}。

规则：
- {level_rule}
- 写一篇短故事，大约 5–6 个句子，主题：「{title}」。
- 只用中文；不要英文、不要标题、不要解释、不要 markdown、不要编号列表。
- 内容简单、连贯，适合听后理解练习。"""


async def generate_listening_story(*, level: str, topic_title: str) -> str:
    """Сгенерировать короткий китайский рассказ для аудирования (отдельный промпт)."""
    title = (topic_title or "").strip() or "日常生活"
    return await chat_completion(
        system=build_listening_story_prompt(level=level, topic_title=title),
        messages=[
            {
                "role": "user",
                "content": f"请写一篇关于「{title}」的短故事（约 5–6 句）。",
            }
        ],
        temperature=0.7,
    )
