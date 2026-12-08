# zhongwen-assistant

Веб-тренажёр аудирования китайского: короткий рассказ (LLM) + озвучка (TTS) + тест на понимание. Уровень ученика (HSK) подставляется в промпт генерации. Офлайн и магазины приложений не входят в MVP.

Поэтапный план продукта: [docs/ROADMAP.md](docs/ROADMAP.md) (LLM отдельно от TTS; диалог-ассистент снят).

## Репозиторий

Локальный bare remote (как `anlatary`):

```bash
git clone /home/rush/share/zhongwen-assistant zhongwen-assistant
cd zhongwen-assistant
```

Рабочая копия по умолчанию: `/home/rush/repo/zhongwen-assistant`, `origin` → `/home/rush/share/zhongwen-assistant`.

## Схема

```
PWA (web/)  →  HTTPS  →  Thin API (api/)  →  LLM | TTS  (отдельные модули)
                                              └─ learning (HSK level)
```

Ключи провайдеров только на бэкенде. Скопируйте [`.env.example`](.env.example) в `api/.env` и заполните `LLM_*` и `TTS_*`. Файл `.env` и `api/data/*.db` в git не коммитить.

## Сейчас

- Выбор пола → `user.gender` + `voice_id` в SQLite (без имени и персоны)
- **听力:** каталог тем, `POST /listening` (рассказ + 3 MCQ + TTS), история, квиз
- **HSK:** `PATCH /me` `{ "level": "hsk1"|"hsk2"|"hsk3" }` → `user.level`; UI шкалы; генерация учитывает уровень
- **TTS:** голос из профиля при генерации упражнения; `GET /listening/{id}/audio`
- **PWA:** `web/public/manifest.webmanifest` + иконки; installable. **Без офлайна** (нет service worker cache)

Чата (`/chat`), сессий и STT нет.

### Контракт `GET /me`

```json
{
  "user": {
    "id": "default",
    "level": "hsk1",
    "gender": "female",
    "voice_id": "zh-CN-female-1"
  },
  "needs_onboarding": false
}
```

До онбординга `gender` / `voice_id` — `null`, `needs_onboarding` — `true`.

### Контракт `PATCH /me`

```json
{ "level": "hsk2" }
```

Ответ как у `GET /me`. Допустимо: `hsk1`, `hsk2`, `hsk3`.

### Контракт `POST /onboarding`

```json
{ "gender": "female" }
```

Пишет `gender` и `voice_id` на пользователя. Повторный вызов идемпотентен (`created: false`). LLM не нужен.

### Контракт `POST /listening`

```json
{ "topic_id": "morning" }
```

Успех: метаданные упражнения (текст, вопросы без ключей до сдачи). Аудио: `GET /listening/{id}/audio`. Сдача: `POST /listening/{id}/attempt`. Нет онбординга → 400; нет `LLM_*` / `TTS_*` → 503.

### Контракт `POST /tts`

```json
{ "text": "你好", "voice_id": "zh-CN-female-1" }
```

Успех: сырые байты `audio/mpeg`. Без `voice_id` берётся голос профиля. Пустой `text` → 400; нет `TTS_*` → 503.

## Запуск

Нужны `LLM_*` и `TTS_*` (для генерации упражнений).

```bash
make setup   # один раз: venv, deps, api/.env (из .env.example), npm install
# отредактируйте api/.env — заполните LLM_* и TTS_*
make up      # API :8000 + Vite :5173 (Ctrl+C останавливает оба)
```

Отдельно: `make api`, `make web`. SQLite: `api/data/app.db` (создаётся автоматически).

Web: `http://localhost:5173`. API: `http://localhost:8000`, docs: `http://localhost:8000/docs`.

### Тесты

```bash
make test   # pytest в api/ (временная SQLite, LLM/TTS замоканы)
```

### Деплой (Amvera)

Один контейнер (API + собранный web), данные в `/data`: [docs/amvera-deploy.md](docs/amvera-deploy.md).
