# zhongwen-assistant

Веб-ассистент для изучения китайского: речь и текст через облачные STT / LLM / TTS, уровень ученика подстраивается в промпте. Офлайн и магазины приложений не входят в MVP.

Поэтапный план продукта: [docs/ROADMAP.md](docs/ROADMAP.md) (LLM отдельно от STT/TTS, память профилей в SQLite).

## Репозиторий

Локальный bare remote (как `anlatary`):

```bash
git clone /home/rush/share/zhongwen-assistant zhongwen-assistant
cd zhongwen-assistant
```

Рабочая копия по умолчанию: `/home/rush/zhongwen-assistant`, `origin` → `/home/rush/share/zhongwen-assistant`.

## Схема

```
PWA (web/)  →  HTTPS  →  Thin API (api/)  →  LLM | STT | TTS  (отдельные модули)
```

Ключи провайдеров только на бэкенде. Скопируйте [`.env.example`](.env.example) в `api/.env` и заполните значения. Файл `.env` в git не коммитить.

## Запуск

### API

```bash
cd api
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example .env   # при необходимости
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Web

```bash
cd web
npm install
npm run dev
```

Откройте URL Vite (обычно `http://localhost:5173`). API: `http://localhost:8000`, docs: `http://localhost:8000/docs`.

Сейчас `/chat`, `/stt`, `/tts` — заглушки (echo), без реальных провайдеров.
