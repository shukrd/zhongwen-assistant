# zhongwen-assistant

Веб-ассистент для изучения китайского: речь и текст через облачные STT / LLM / TTS, уровень ученика подстраивается в промпте. Офлайн и магазины приложений не входят в MVP.

Поэтапный план продукта: [docs/ROADMAP.md](docs/ROADMAP.md) (LLM отдельно от STT/TTS, память профилей в SQLite).

## Репозиторий

Локальный bare remote (как `anlatary`):

```bash
git clone /home/rush/share/zhongwen-assistant zhongwen-assistant
cd zhongwen-assistant
```

Рабочая копия по умолчанию: `/home/rush/repo/zhongwen-assistant`, `origin` → `/home/rush/share/zhongwen-assistant`.

## Схема

```
PWA (web/)  →  HTTPS  →  Thin API (api/)  →  LLM | STT | TTS  (отдельные модули)
```

Ключи провайдеров только на бэкенде. Скопируйте [`.env.example`](.env.example) в `api/.env` и заполните `LLM_*`. Файл `.env` и `api/data/*.db` в git не коммитить.

## Этап 2 (сейчас)

- Выбор пола ассистента → имя + `voice_id` в SQLite
- Сессии: `POST /sessions` (если есть открытая — вернуть её), `POST /sessions/{id}/end` → LLM-extract → merge фактов
- Текстовый чат: `POST /chat` с обязательным `session_id`; реплики на сервере
- `GET /me` включает `active_session` (с сообщениями); `/stt` и `/tts` пока заглушки

## Запуск

Нужны `LLM_API_KEY`, `LLM_BASE_URL` (OpenAI-compatible, например `https://api.openai.com/v1`), `LLM_MODEL` в `api/.env`.

```bash
make setup   # один раз: venv, deps, api/.env (из .env.example), npm install
# отредактируйте api/.env — заполните LLM_*
make up      # API :8000 + Vite :5173 (Ctrl+C останавливает оба)
```

Отдельно: `make api`, `make web`. SQLite: `api/data/app.db` (создаётся автоматически).

Web: `http://localhost:5173`. API: `http://localhost:8000`, docs: `http://localhost:8000/docs`.

### Тесты

```bash
make test   # pytest в api/ (временная SQLite, LLM замокан)
```
