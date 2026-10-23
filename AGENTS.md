# zhongwen-assistant — agent brief

Chinese learning assistant (web/PWA). Online only; cloud STT → LLM → TTS via a thin BFF.

## Layout

- `web/` — Vite + React + TypeScript (client)
- `api/` — FastAPI BFF (secrets, provider calls)

## Rules

- API keys only in `api/.env` (from `.env.example`). Never put provider SDKs or secrets in `web/`.
- Adapt learner level via prompt / request field; no DB in MVP.
- Keep the API a thin proxy: `/chat`, `/stt`, `/tts` (+ `/health`).
- No offline mode, no app-store packaging in MVP.
