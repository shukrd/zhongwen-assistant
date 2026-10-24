# zhongwen-assistant — agent brief

Chinese learning assistant (web/PWA). Online only. Product plan: [docs/ROADMAP.md](docs/ROADMAP.md).

## Layout

- `web/` — Vite + React + TypeScript (client)
- `api/` — FastAPI BFF (secrets, provider calls)
- `docs/ROADMAP.md` — phased product plan

## Rules

- API keys only in `api/.env` (from `.env.example`). Never put provider SDKs or secrets in `web/`.
- **LLM is a separate module** (`LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`). Do not call STT/TTS from the LLM client.
- **TTS** is a separate module (`TTS_API_KEY`, `TTS_BASE_URL`, `TTS_MODEL`, optional `TTS_VOICE_MAP`). Do not call LLM/STT from the TTS client.
- **STT** is a separate module (`STT_API_KEY`, `STT_BASE_URL`, optional `STT_MODEL`). Do not call LLM/TTS from the STT client. Client pipeline: mic → `/stt` → `/chat` → optional `/tts`.
- Profiles / session memory: SQLite (`api/data/app.db`), single local user, no auth in early stages.
- Adapt learner level via prompt + stored profile fields (`user.level`, `PATCH /me`).
- Keep the BFF thin: onboarding, chat, sessions, `/stt`, `/tts`, `/health` as they appear in the roadmap.
- **Learning UX** (stage 5): pinyin + word highlights via `api/app/learning.py` (pypinyin + small HSK lists) — not via LLM/STT/TTS. Chat UI shows HSK level controls. PWA web app manifest for installability.
- **No offline mode**: no service-worker cache / sync queue; app requires network. No app-store packaging in early stages.
