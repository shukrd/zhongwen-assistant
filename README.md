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

Ключи провайдеров только на бэкенде. Скопируйте [`.env.example`](.env.example) в `api/.env` и заполните `LLM_*`, при необходимости `TTS_*` и `STT_*`. Файл `.env` и `api/data/*.db` в git не коммитить.

## Этап 4 (сейчас)

- Выбор пола ассистента → имя + `voice_id` (`zh-CN-female-1` / `zh-CN-male-1`) в SQLite
- Сессии: `POST /sessions`, `POST /sessions/{id}/end` → LLM-extract → merge фактов
- Текстовый чат: `POST /chat` с `session_id`
- **TTS:** `POST /tts` → бинарное `audio/mpeg`; голос из `assistant.voice_id` (без ключа → 503, чат не ломается)
- **STT:** `POST /stt` → JSON `{ "text" }` (OpenAI-compatible `/audio/transcriptions`, предпочтительно `language=zh`)
- UI: кнопка **听** у ответа; кнопка **说** — запись → `/stt` → тот же поток, что Send; автоplay TTS после ответа (best-effort)

Клиентский пайплайн голоса: `mic → /stt → /chat → (/tts)`. Отдельный `POST /turn` не используется.

### Контракт `POST /stt`

Multipart form field `audio` (файл: webm / mp4 / ogg / wav и т.п.). Успех:

```json
{ "text": "你好" }
```

Пустой файл → 400; нет `STT_API_KEY` / `STT_BASE_URL` → 503. Эндпоинт не пишет в сессию и не вызывает `/chat`.

### Контракт `POST /tts`

```json
{ "text": "你好", "voice_id": "zh-CN-female-1" }
```

`voice_id` опционален: если не передан — берётся из профиля ассистента. Успех: тело ответа — сырые байты аудио (`Content-Type: audio/mpeg`), заголовки `X-Voice-Id`, `X-Provider-Voice`. Пустой `text` → 400; нет `TTS_*` → 503.

## Запуск

Нужны `LLM_*`. Для озвучки — `TTS_API_KEY`, `TTS_BASE_URL` (например `https://api.openai.com/v1`), опционально `TTS_MODEL=tts-1`. Для голосового ввода — `STT_API_KEY`, `STT_BASE_URL`, опционально `STT_MODEL=whisper-1`.

```bash
make setup   # один раз: venv, deps, api/.env (из .env.example), npm install
# отредактируйте api/.env — заполните LLM_* и при необходимости TTS_* / STT_*
make up      # API :8000 + Vite :5173 (Ctrl+C останавливает оба)
```

Отдельно: `make api`, `make web`. SQLite: `api/data/app.db` (создаётся автоматически).

Web: `http://localhost:5173`. API: `http://localhost:8000`, docs: `http://localhost:8000/docs`.

### Тесты

```bash
make test   # pytest в api/ (временная SQLite, LLM/TTS/STT замоканы)
```
