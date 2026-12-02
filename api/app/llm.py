"""OpenAI-compatible Chat Completions client. Separate from TTS. Listening stories only."""

from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx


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


def _level_guidance(level: str) -> str:
    key = (level or "hsk1").strip().lower()
    if key == "hsk3":
        return "用清晰、自然的中文（约 HSK1–3），仍保持简短，每条一两句。"
    if key == "hsk2":
        return "用简单中文（约 HSK1–2），可稍长一点，每条一两句。"
    return "只用最简单的词和短句（约 HSK1），每条回复一两句即可。"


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


def build_listening_story_prompt(*, level: str, topic_title: str) -> str:
    """Системный промпт рассказа + 3 MCQ для аудирования на уровне HSK ученика."""
    level_label = (level or "hsk1").strip().lower()
    if level_label not in ("hsk1", "hsk2", "hsk3"):
        level_label = "hsk1"
    level_rule = _level_guidance(level_label)
    title = (topic_title or "").strip() or "日常生活"
    return f"""你是中文听力练习写作者。学习者水平约 {level_label.upper()}。

规则：
- {level_rule}
- 写一篇短故事，大约 8 个句子，主题：「{title}」。
- 再写 3 道听力理解选择题（中文），都可根据故事明确作答：
  1) 事实（谁/在哪里/做了什么）
  2) 细节（时间/物品/数量等）
  3) 简单联系（顺序、原因或感受）
- 每题恰好 3 个选项，只有 1 个正确；干扰项合理但明显不对。
- 只用中文；不要英文、不要解释、不要 markdown。

只返回一个 JSON 对象，不要其它文字：
{{
  "text": "故事全文……",
  "questions": [
    {{"prompt": "问题？", "choices": ["A", "B", "C"], "answer_index": 0}},
    {{"prompt": "问题？", "choices": ["A", "B", "C"], "answer_index": 1}},
    {{"prompt": "问题？", "choices": ["A", "B", "C"], "answer_index": 2}}
  ]
}}

answer_index 必须是 0、1 或 2。"""


def parse_listening_story(raw: str) -> dict[str, Any]:
    """Разобрать JSON рассказа + 3 вопроса; бросает RuntimeError при невалидных данных."""
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            raise RuntimeError("LLM listening did not return JSON") from None
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise RuntimeError("LLM listening returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise RuntimeError("LLM listening JSON must be an object")

    story = data.get("text")
    if not isinstance(story, str) or not story.strip():
        raise RuntimeError("LLM listening JSON missing text")
    questions_raw = data.get("questions")
    if not isinstance(questions_raw, list) or len(questions_raw) != 3:
        raise RuntimeError("LLM listening JSON must have exactly 3 questions")

    questions: list[dict[str, Any]] = []
    for item in questions_raw:
        if not isinstance(item, dict):
            raise RuntimeError("LLM listening question must be an object")
        prompt = item.get("prompt")
        choices = item.get("choices")
        answer_index = item.get("answer_index")
        if not isinstance(prompt, str) or not prompt.strip():
            raise RuntimeError("LLM listening question missing prompt")
        if not isinstance(choices, list) or len(choices) != 3:
            raise RuntimeError("LLM listening question must have exactly 3 choices")
        cleaned_choices: list[str] = []
        for choice in choices:
            if not isinstance(choice, str) or not choice.strip():
                raise RuntimeError("LLM listening choice must be non-empty string")
            cleaned_choices.append(choice.strip())
        if not isinstance(answer_index, int) or isinstance(answer_index, bool):
            raise RuntimeError("LLM listening answer_index must be 0, 1, or 2")
        if answer_index not in (0, 1, 2):
            raise RuntimeError("LLM listening answer_index must be 0, 1, or 2")
        questions.append(
            {
                "prompt": prompt.strip(),
                "choices": cleaned_choices,
                "answer_index": answer_index,
            }
        )

    return {"text": story.strip(), "questions": questions}


async def generate_listening_story(*, level: str, topic_title: str) -> dict[str, Any]:
    """Сгенерировать рассказ + 3 MCQ (JSON). Одна повторная попытка при битом ответе."""
    title = (topic_title or "").strip() or "日常生活"
    system = build_listening_story_prompt(level=level, topic_title=title)
    user_content = (
        f"请写一篇关于「{title}」的短故事（约 8 句），并给出 3 道选择题（严格 JSON）。"
    )
    last_error: Exception | None = None
    for _ in range(2):
        raw = await chat_completion(
            system=system,
            messages=[{"role": "user", "content": user_content}],
            temperature=0.7,
        )
        try:
            return parse_listening_story(raw)
        except (RuntimeError, json.JSONDecodeError) as exc:
            last_error = exc
            user_content = (
                f"上一份回答无效（{exc}）。请重新输出关于「{title}」的严格 JSON："
                "text + 恰好 3 道题，每题 3 个选项与 answer_index。"
            )
    raise RuntimeError(f"LLM listening JSON invalid after retry: {last_error}")
