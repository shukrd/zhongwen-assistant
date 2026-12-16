# Деплой на Amvera

Один контейнер: собранный PWA (`web/dist`) + FastAPI на порту **8000**. SQLite и mp3 — в постоянном хранилище **`/data`** (`ZH_DATA_DIR`).

## 1. Создать приложение

1. [Личный кабинет Amvera](https://cloud.amvera.ru) → **Создать приложение** → регион (например Москва).
2. **Подключить GitHub** → репозиторий `shukrd/zhongwen-assistant`, ветка `main`.
3. Убедиться, что в корне репозитория есть `Dockerfile` и `amvera.yaml` (сборка через Docker, `containerPort: 8000`, `persistenceMount: /data`).

## 2. Переменные окружения

В разделе приложения **Переменные** (секреты в git не кладём):

| Переменная | Пример | Зачем |
|---|---|---|
| `LLM_API_KEY` | *(ваш ключ)* | генерация рассказа |
| `LLM_BASE_URL` | `https://api.aitunnel.ru/v1` | OpenAI-compatible |
| `LLM_MODEL` | *(модель)* | |
| `TTS_API_KEY` | *(ваш ключ)* | озвучка |
| `TTS_BASE_URL` | `https://api.aitunnel.ru/v1` | |
| `TTS_MODEL` | `qwen-audio-3.0-tts-plus` | при необходимости |
| `TTS_PROVIDER` | `qwen` | если Qwen |
| `TTS_VOICE_MAP_PAIRS` | `zh-CN-female-1:longanlingxin,zh-CN-male-1:longanlufeng` | кастомный маппинг голосов **без кавычек** (в UI Amvera нельзя сохранить JSON в `TTS_VOICE_MAP`) |
| `TTS_VOICE_MAP` | — | **не задавать в Amvera**; локально в `api/.env` — JSON. На проде при Qwen обычно достаточно `TTS_PROVIDER=qwen` и дефолтов в коде |
| `CORS_ORIGINS` | `https://ваш-домен.amvera.app` | опционально при одном домене |
| `ZH_DATA_DIR` | `/data` | уже в Dockerfile; дублировать в UI для ясности |

`STATIC_DIR` в образе задаётся как `/app/static`, менять не нужно.

## 3. Сборка и домен

1. **Конфигурация** → **Собрать** (или push в подключённую ветку).
2. Дождаться статуса **Запущено**.
3. **Домены** → создать бесплатное имя `*.amvera.app`.

Проверка: `https://<домен>/health` → `{"status":"ok"}`, в браузере открывается UI.

## 4. Приёмка курса

- Онбординг → упражнение → история.
- **Репозиторий** → вкладка **Data**: после генерации должны появиться файлы в `/data` (БД и mp3).
- Пересборка без потери: перезапуск контейнера, те же записи в истории.

## 5. Доступ для проверяющего

В приложении нет login. Варианты:

- приватный GitHub + invite;
- пароль на уровне Amvera/домена, если доступен basic auth;
- логин/пароль в личном сообщении (не в репозитории).

## 6. Локальная проверка образа (по желанию)

```bash
docker build -t zhongwen-assistant .
docker run --rm -p 8000:8000 -v "$(pwd)/api/data:/data" \
  -e LLM_API_KEY=... -e LLM_BASE_URL=... -e LLM_MODEL=... \
  -e TTS_API_KEY=... -e TTS_BASE_URL=... -e TTS_MODEL=... \
  zhongwen-assistant
```

Открыть `http://localhost:8000`.

## Коммит для сдачи

После успешного деплоя в отчёте указать URL Amvera и hash коммита, с которого собиралось приложение.