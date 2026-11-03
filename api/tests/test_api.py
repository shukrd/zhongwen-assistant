"""Stage-1/2 API: onboarding, sessions, chat, fact extract (LLM mocked)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import db, llm
from app.main import app


def test_health(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_me_needs_onboarding(client: TestClient) -> None:
    r = client.get("/me")
    assert r.status_code == 200
    data = r.json()
    assert data["needs_onboarding"] is True
    assert data["assistant"] is None
    assert data["active_session"] is None
    assert data["user"]["id"] == "default"
    assert data["user"]["level"] == "hsk1"


def test_onboarding_creates_assistant_and_greeting(
    client: TestClient, mock_llm: list
) -> None:
    r = client.post("/onboarding", json={"gender": "female"})
    assert r.status_code == 200
    data = r.json()
    assert data["created"] is True
    assert data["assistant"]["gender"] == "female"
    assert data["assistant"]["name"]
    assert data["assistant"]["voice_id"] == "zh-CN-female-1"
    assert data["greeting"]
    assert "你好" in data["greeting"] or data["assistant"]["name"] in data["greeting"]
    assert mock_llm  # greeting went through LLM

    me = client.get("/me").json()
    assert me["needs_onboarding"] is False
    assert me["assistant"]["name"] == data["assistant"]["name"]


def test_onboarding_idempotent_keeps_name(client: TestClient) -> None:
    first = client.post("/onboarding", json={"gender": "male"}).json()
    assert first["created"] is True
    name = first["assistant"]["name"]

    second = client.post("/onboarding", json={"gender": "female"}).json()
    assert second["created"] is False
    assert second["greeting"] is None
    assert second["assistant"]["name"] == name
    assert second["assistant"]["gender"] == "male"


def test_onboarding_without_llm_config_returns_503(
    tmp_db, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(key, raising=False)
    with TestClient(app) as client:
        r = client.post("/onboarding", json={"gender": "female"})
    assert r.status_code == 503
    assert db.get_assistant() is None


def test_sessions_require_onboarding(client: TestClient) -> None:
    r = client.post("/sessions", json={})
    assert r.status_code == 400


def test_create_session_returns_existing_open(client: TestClient) -> None:
    client.post("/onboarding", json={"gender": "female"})
    first = client.post(
        "/sessions",
        json={"seed_messages": [{"role": "assistant", "content": "你好！"}]},
    ).json()
    assert first["created"] is True
    assert first["session"]["ended_at"] is None
    assert len(first["session"]["messages"]) == 1

    second = client.post("/sessions", json={}).json()
    assert second["created"] is False
    assert second["session"]["id"] == first["session"]["id"]
    assert len(second["session"]["messages"]) == 1

    me = client.get("/me").json()
    assert me["active_session"]["id"] == first["session"]["id"]


def test_chat_requires_onboarding(client: TestClient) -> None:
    r = client.post(
        "/chat",
        json={"session_id": "missing", "message": "你好"},
    )
    assert r.status_code == 400


def test_chat_requires_session(client: TestClient) -> None:
    client.post("/onboarding", json={"gender": "female"})
    r = client.post("/chat", json={"message": "你好"})
    assert r.status_code == 422


def test_chat_returns_llm_reply(client: TestClient, mock_llm: list) -> None:
    client.post("/onboarding", json={"gender": "female"})
    session = client.post("/sessions", json={}).json()["session"]
    mock_llm.clear()

    r = client.post(
        "/chat",
        json={"session_id": session["id"], "message": "你好"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["reply"]
    assert data["level"] == "hsk1"
    assert data["session_id"] == session["id"]
    # Deterministic pinyin (pypinyin) on typical Chinese mock reply.
    assert data["pinyin"]
    assert "nǐ" in data["pinyin"] or "ni" in data["pinyin"].casefold()
    assert data["segments"]
    assert "".join(s["text"] for s in data["segments"]) == data["reply"]
    assert mock_llm
    assert mock_llm[-1]["messages"][-1] == {"role": "user", "content": "你好"}

    me = client.get("/me").json()
    roles = [m["role"] for m in me["active_session"]["messages"]]
    assert roles == ["user", "assistant"]


def test_patch_me_updates_level(client: TestClient, mock_llm: list) -> None:
    client.post("/onboarding", json={"gender": "female"})
    assert client.get("/me").json()["user"]["level"] == "hsk1"

    patched = client.patch("/me", json={"level": "hsk2"})
    assert patched.status_code == 200
    assert patched.json()["user"]["level"] == "hsk2"
    assert client.get("/me").json()["user"]["level"] == "hsk2"

    session = client.post("/sessions", json={}).json()["session"]
    mock_llm.clear()
    r = client.post(
        "/chat",
        json={"session_id": session["id"], "message": "你好"},
    )
    assert r.status_code == 200
    assert r.json()["level"] == "hsk2"
    assert "HSK2" in mock_llm[-1]["system"]


def test_patch_me_rejects_invalid_level(client: TestClient) -> None:
    r = client.patch("/me", json={"level": "hsk9"})
    assert r.status_code == 422


def test_chat_without_llm_config_returns_503(
    tmp_db, llm_env, mock_llm, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(app) as client:
        client.post("/onboarding", json={"gender": "female"})
        session_id = client.post("/sessions", json={}).json()["session"]["id"]

        async def failing_chat(**_kwargs: object) -> str:
            raise llm.LlmNotConfiguredError("LLM is not configured")

        monkeypatch.setattr(llm, "chat_completion", failing_chat)
        r = client.post(
            "/chat",
            json={"session_id": session_id, "message": "你好"},
        )
    assert r.status_code == 503


def test_session_end_merges_facts_and_second_chat_sees_them(
    client: TestClient, mock_llm: list
) -> None:
    client.post("/onboarding", json={"gender": "female"})
    session_id = client.post("/sessions", json={}).json()["session"]["id"]
    client.post(
        "/chat",
        json={"session_id": session_id, "message": "我住在上海，喜欢喝茶"},
    )
    name_before = client.get("/me").json()["assistant"]["name"]
    voice_before = client.get("/me").json()["assistant"]["voice_id"]
    mock_llm.clear()

    end = client.post(f"/sessions/{session_id}/end")
    assert end.status_code == 200
    body = end.json()
    assert body["session"]["ended_at"]
    assert "住在上海" in body["user"]["notes"]
    assert "喜欢喝茶" in body["user"]["interests"]
    assert "喜欢看书" in body["assistant"]["self_facts"]
    assert body["added"]["user_notes"] == ["住在上海"]
    assert body["assistant"]["name"] == name_before
    assert body["assistant"]["voice_id"] == voice_before
    assert any("信息抽取" in c["system"] for c in mock_llm)

    me = client.get("/me").json()
    assert me["active_session"] is None

    # Idempotent merge: end again is 409; re-extract + merge would dedup.
    assert client.post(f"/sessions/{session_id}/end").status_code == 409

    # Second session: system prompt / reply reflects memory.
    mock_llm.clear()
    s2 = client.post("/sessions", json={}).json()["session"]["id"]
    r = client.post(
        "/chat",
        json={"session_id": s2, "message": "你好"},
    )
    assert r.status_code == 200
    assert "住在上海" in r.json()["reply"] or "喜欢看书" in r.json()["reply"]
    assert "住在上海" in mock_llm[-1]["system"]
    assert "喜欢看书" in mock_llm[-1]["system"]


def test_merge_dedup_on_repeated_end_extract(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client.post("/onboarding", json={"gender": "female"})
    s1 = client.post("/sessions", json={}).json()["session"]["id"]
    client.post("/chat", json={"session_id": s1, "message": "我喜欢音乐"})

    async def extract_once(_messages: list) -> llm.ExtractedFacts:
        return llm.ExtractedFacts(
            user_notes=["住在上海"],
            user_interests=["喜欢音乐"],
            assistant_self_facts=["喜欢看书"],
            user_display_name=None,
        )

    monkeypatch.setattr(llm, "extract_session_facts", extract_once)
    first = client.post(f"/sessions/{s1}/end").json()
    assert first["added"]["user_notes"] == ["住在上海"]

    # Manually merge same facts again (simulates second extract with duplicates).
    user = db.get_user()
    assistant = db.get_assistant()
    assert assistant is not None
    notes, added_notes = db.merge_string_list(user.notes, ["住在上海", " 住在上海 "])
    interests, added_interests = db.merge_string_list(
        user.interests, ["喜欢音乐"]
    )
    facts, added_facts = db.merge_string_list(
        assistant.self_facts, ["喜欢看书"]
    )
    assert added_notes == []
    assert added_interests == []
    assert added_facts == []
    assert notes.count("住在上海") == 1
    assert interests == ["喜欢音乐"]
    assert facts == ["喜欢看书"]


def test_end_session_without_llm_returns_503(
    tmp_db, llm_env, mock_llm, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(app) as client:
        client.post("/onboarding", json={"gender": "female"})
        session_id = client.post("/sessions", json={}).json()["session"]["id"]

        async def failing_extract(_messages: list) -> llm.ExtractedFacts:
            raise llm.LlmNotConfiguredError("LLM is not configured")

        monkeypatch.setattr(llm, "extract_session_facts", failing_extract)
        r = client.post(f"/sessions/{session_id}/end")
    assert r.status_code == 503
    assert db.get_session(session_id).ended_at is None  # type: ignore[union-attr]


def test_stt_returns_text(
    client: TestClient, stt_env, mock_stt_http: list, mock_llm: list
) -> None:
    before = len(mock_llm)
    r = client.post(
        "/stt",
        files={"audio": ("clip.webm", b"fake-audio-bytes", "audio/webm")},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["text"] == "你好，我在学习中文。"
    assert data["raw_text"] == "你好，我在学习中文。"
    assert "stub" not in data
    assert mock_stt_http
    assert mock_stt_http[-1]["url"].endswith("/audio/transcriptions")
    assert mock_stt_http[-1]["data"].get("language") == "zh"
    assert mock_stt_http[-1]["data"].get("model") == "whisper-1"
    assert "prompt" not in mock_stt_http[-1]["data"]
    assert mock_stt_http[-1]["files"]["filename"] == "clip.webm"
    assert mock_stt_http[-1]["files"]["nbytes"] == len(b"fake-audio-bytes")
    assert len(mock_llm) == before  # no LLM correction without session_id


def test_stt_with_session_corrects_and_sends_prompt(
    client: TestClient, stt_env, mock_stt_http: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    client.post("/onboarding", json={"gender": "female"})
    session_id = client.post("/sessions", json={}).json()["session"]["id"]
    db.add_message(session_id, "assistant", "你喜欢喝茶吗？")

    async def fake_correct(
        *,
        raw_text: str,
        pinyin: str,
        history: list[dict[str, str]],
        level: str,
    ) -> str:
        assert raw_text == "你好，我在学习中文。"
        assert pinyin  # learning.pinyin_line should produce syllables
        assert any("喝茶" in m.get("content", "") for m in history)
        assert level in ("hsk1", "hsk2", "hsk3")
        return "你好，我在学中文。"

    monkeypatch.setattr(llm, "correct_stt_transcript", fake_correct)

    r = client.post(
        "/stt",
        data={"session_id": session_id},
        files={"audio": ("clip.webm", b"fake-audio-bytes", "audio/webm")},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["raw_text"] == "你好，我在学习中文。"
    assert data["text"] == "你好，我在学中文。"
    assert mock_stt_http[-1]["data"].get("prompt")
    assert "喝茶" in mock_stt_http[-1]["data"]["prompt"]


def test_stt_correction_failure_falls_back_to_raw(
    client: TestClient, stt_env, mock_stt_http: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    client.post("/onboarding", json={"gender": "female"})
    session_id = client.post("/sessions", json={}).json()["session"]["id"]

    async def failing_correct(**_kwargs: object) -> str:
        raise RuntimeError("correct boom")

    monkeypatch.setattr(llm, "correct_stt_transcript", failing_correct)

    r = client.post(
        "/stt",
        data={"session_id": session_id},
        files={"audio": ("clip.webm", b"fake-audio-bytes", "audio/webm")},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["text"] == "你好，我在学习中文。"
    assert data["raw_text"] == data["text"]


def test_stt_rejects_over_edited_correction(
    client: TestClient, stt_env, mock_stt_http: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    client.post("/onboarding", json={"gender": "female"})
    session_id = client.post("/sessions", json={}).json()["session"]["id"]

    async def rewrite_correct(**_kwargs: object) -> str:
        # Far from ASR text — gate should keep raw.
        return "我想去北京旅行，明天早上见。"

    monkeypatch.setattr(llm, "correct_stt_transcript", rewrite_correct)

    r = client.post(
        "/stt",
        data={"session_id": session_id},
        files={"audio": ("clip.webm", b"fake-audio-bytes", "audio/webm")},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["raw_text"] == "你好，我在学习中文。"
    assert data["text"] == data["raw_text"]


def test_stt_empty_upload_returns_400(
    client: TestClient, stt_env, mock_stt_http: list
) -> None:
    r = client.post(
        "/stt",
        files={"audio": ("empty.webm", b"", "audio/webm")},
    )
    assert r.status_code == 400
    assert mock_stt_http == []


def test_stt_without_config_returns_503(
    tmp_db, llm_env, mock_llm, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in ("STT_API_KEY", "STT_BASE_URL", "STT_MODEL"):
        monkeypatch.delenv(key, raising=False)
    with TestClient(app) as client:
        r = client.post(
            "/stt",
            files={"audio": ("clip.webm", b"fake", "audio/webm")},
        )
    assert r.status_code == 503


def test_tts_returns_audio(
    client: TestClient, tts_env, mock_tts_http: list
) -> None:
    client.post("/onboarding", json={"gender": "female"})
    r = client.post("/tts", json={"text": "你好"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("audio/")
    assert r.content.startswith(b"FAKE-MP3:")
    assert r.headers.get("x-voice-id") == "zh-CN-female-1"
    assert r.headers.get("x-provider-voice") == "nova"
    assert mock_tts_http
    assert mock_tts_http[-1]["json"]["voice"] == "nova"
    assert mock_tts_http[-1]["json"]["input"] == "你好"
    assert mock_tts_http[-1]["url"].endswith("/audio/speech")


def test_tts_maps_female_and_male_voices(
    client: TestClient, tts_env, mock_tts_http: list
) -> None:
    client.post("/onboarding", json={"gender": "female"})
    female = client.post(
        "/tts", json={"text": "你好", "voice_id": "zh-CN-female-1"}
    )
    assert female.status_code == 200
    assert female.headers.get("x-provider-voice") == "nova"
    female_audio = female.content

    male = client.post(
        "/tts", json={"text": "你好", "voice_id": "zh-CN-male-1"}
    )
    assert male.status_code == 200
    assert male.headers.get("x-provider-voice") == "onyx"
    assert male.content != female_audio
    assert male.content == b"FAKE-MP3:onyx"


def test_tts_empty_text_returns_400(
    client: TestClient, tts_env, mock_tts_http: list
) -> None:
    client.post("/onboarding", json={"gender": "female"})
    r = client.post("/tts", json={"text": "   "})
    assert r.status_code == 400
    assert mock_tts_http == []


def test_tts_without_config_returns_503(
    tmp_db, llm_env, mock_llm, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in ("TTS_API_KEY", "TTS_BASE_URL", "TTS_MODEL"):
        monkeypatch.delenv(key, raising=False)
    with TestClient(app) as client:
        client.post("/onboarding", json={"gender": "female"})
        r = client.post("/tts", json={"text": "你好"})
    assert r.status_code == 503


def test_cors_preflight(client: TestClient) -> None:
    r = client.options(
        "/onboarding",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert r.status_code == 200
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
