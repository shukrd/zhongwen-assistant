# zhongwen-assistant — agent brief

Chinese listening trainer (web/PWA). Online only. Product plan: [docs/ROADMAP.md](docs/ROADMAP.md).

## Layout

- `web/` — Vite + React + TypeScript (client)
- `api/` — FastAPI BFF (secrets, provider calls)
- `docs/ROADMAP.md` — phased product plan

## Rules

- API keys only in `api/.env` (from `.env.example`). Never put provider SDKs or secrets in `web/`.
- **LLM is a separate module** (`LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`). Do not call TTS from the LLM client. Used for listening story + MCQ generation only.
- **TTS** is a separate module (`TTS_API_KEY`, `TTS_BASE_URL`, `TTS_MODEL`, optional `TTS_VOICE_MAP`). Do not call LLM from the TTS client.
- **No STT** in the product (removed with chat). Do not add `/stt` or mic → chat pipelines.
- Profiles: SQLite (`api/data/app.db`), single local user, no auth in early stages. Voice lives on `user` (`gender`, `voice_id`) after `POST /onboarding`. No assistant persona, sessions, or fact memory.
- Adapt learner level via prompt + stored profile fields (`user.level`, `PATCH /me`).
- Keep the BFF thin: onboarding (voice), `/me`, `/listening`, `/tts`, `/health`.
- **Learning UX:** HSK level controls in the listening UI. Pinyin / word highlights are not part of listening. PWA web app manifest for installability.
- **No offline mode**: no service-worker cache / sync queue; app requires network. No app-store packaging in early stages.
- **No chat / assistant mode**: do not restore 对话, `/chat`, or session distill unless the product plan is explicitly changed.
