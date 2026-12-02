# Аудит секретов (GitHub ещё не опубликован)

Проверено на коммите `e6baeb955d3d534a3175b979a00f4fb305de085c` (ветка `main`) и на рабочей копии после добавления этих документов.

## Результат

В git **нет** закоммиченных `.env`, ключей, `.pem`, SQLite `*.db`.

| Проверка | Результат |
|---|---|
| `git ls-files` на `.env` / `*.db` / ключи | пусто; в индексе только `.env.example` с пустыми `LLM_API_KEY=` / `TTS_API_KEY=` |
| [`.gitignore`](../.gitignore) | `.env`, `api/.env`, `web/.env`, `web/.env.local`, `api/data/`, `*.db` |
| История (`git log` по `.env`) | файлы с секретами не добавлялись |
| Поиск `sk-…` / заполненных api key в истории | совпадений с реальными ключами нет (только имена переменных, `getenv`, тестовые `test-key`) |

Реальные провайдерские ключи живут только в незакоммиченном `api/.env`. Их значения в этот отчёт не входят.

## Remote

Сейчас `origin` — локальный bare `/home/rush/share/zhongwen-assistant`, не GitHub.

С этой машины:

- `https://github.com` открывается (HTTP 200)
- SSH `git@github.com`: host key добавлен, **публичный ключ GitHub не принимает** (`Permission denied (publickey)`)
- `gh` установлен в `~/.local/bin/gh` (v2.81.0), **`gh auth login` не выполнен**, `GH_TOKEN` нет

Публикация: после `gh auth login` (или SSH-ключа в GitHub) создать пустой репозиторий и добавить второй remote, не затирая локальный `origin` без согласования:

```bash
gh auth login
gh repo create zhongwen-assistant --private --source=. --remote=github --push
```

(`--private`, потому что в приложении нет auth; проверяющему выдать доступ.)

## Сообщения коммитов

Незакоммиченных продуктовых диффов не было. Для документов сдачи предлагается одно сообщение (сверка: только `docs/*.md` ниже):

```
Document course handoff: secrets audit, RU hosting notes, local agent run.

Record verification without changing the listening app or SQLite schema.
```

История `main` уже описывает этапы продукта (онбординг, listening, pytest, снятие чата); переписывать её не нужно.
