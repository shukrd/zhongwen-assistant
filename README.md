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
                                              └─ learning (pinyin / HSK highlight)
```

Ключи провайдеров только на бэкенде. Скопируйте [`.env.example`](.env.example) в `api/.env` и заполните `LLM_*`, при необходимости `TTS_*` и `STT_*`. Файл `.env` и `api/data/*.db` в git не коммитить.

## Этап 5 (сейчас)

- Выбор пола ассистента → имя + `voice_id` в SQLite; сессии + память профилей
- Текстовый чат: `POST /chat` с `session_id`
- **Пиньинь:** `ChatResponse.pinyin` — одна строка с тонами (pypinyin на бэкенде); `segments[]` — `{ text, pinyin, highlight }` для подсветки. Ошибка пиньиня → `pinyin`/`segments` = null, чат жив.
- **Подсветка (эвристика A):** сегменты выше текущего HSK ученика (или вне небольшого встроенного списка) мягко подсвечиваются в bubble. Не словарь и не отдельный экран.
- **HSK:** `PATCH /me` `{ "level": "hsk1"|"hsk2"|"hsk3" }` → `user.level`; UI шкалы в чате; следующий `/chat` учитывает level в промпте.
- **TTS / STT:** как на этапе 3–4 (`说` / `听`); без ключей → 503, текстовый чат жив
- **PWA:** `web/public/manifest.webmanifest` + иконки; installable. **Без офлайна** (нет service worker cache).

Клиентский пайплайн голоса: `mic → /stt → /chat → (/tts)`. Отдельный `POST /turn` не используется.

### Контракт `POST /chat` (ответ)

Вход без изменений: `{ "session_id", "message" }`.

```json
{
  "reply": "你好！今天天气很好。",
  "pinyin": "nǐ hǎo jīn tiān tiān qì hěn hǎo",
  "segments": [
    { "text": "你好", "pinyin": "nǐ hǎo", "highlight": false },
    { "text": "！", "pinyin": null, "highlight": false }
  ],
  "level": "hsk1",
  "session_id": "…"
}
```

`pinyin` — плоская строка на весь ответ (удобно под текстом). `segments` — та же реплика по кускам для подсветки; склеивание `text` даёт `reply`.

### Контракт `PATCH /me`

```json
{ "level": "hsk2" }
```

Ответ как у `GET /me`. Допустимо: `hsk1`, `hsk2`, `hsk3`.

### Контракт `POST /stt`

Multipart form field `audio`. Успех: `{ "text": "你好" }`. Пустой файл → 400; нет `STT_*` → 503.

### Контракт `POST /tts`

```json
{ "text": "你好", "voice_id": "zh-CN-female-1" }
```

Успех: сырые байты `audio/mpeg`. Пустой `text` → 400; нет `TTS_*` → 503.

## Запуск

Нужны `LLM_*`. Для озвучки — `TTS_*`. Для голосового ввода — `STT_*`.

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
