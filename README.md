# auto-release

Ежедневный авто-релиз fe-продуктов ТУ. Дирижёр (orchestrator) собирает состав
релиза, проверяет полноту задач, планирует и гоняет авто-тесты, исполняет волну
деплоя; Telegram-бот — отдельный сервис для подтверждения и уведомлений.

Документация — вложенный клон [evilice/auto-release-docs](https://github.com/evilice/auto-release-docs)
в `docs/` (игнорируется этим репозиторием): видение, цикл релиза Ф0–Ф11,
архитектура, план M0–M7, журнал решений.

## Структура

```
src/auto_release/
├── core/          домен: конфиг, state machine, контракты
├── gitlab/        адаптер GitLab REST (httpx)
├── kaiten/        адаптер Kaiten REST (httpx)
├── orchestrator/  дирижёр: python -m auto_release.orchestrator
└── bot/           Telegram-бот: python -m auto_release.bot
deploy/            docker compose (postgres), .env.example
scripts/           вспомогательные скрипты (check_access.py)
tests/
```

## Запуск (MVP, машина sp)

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp deploy/.env.example .env   # заполнить токены
docker compose -f deploy/docker-compose.yml up -d db
.venv/bin/python scripts/check_access.py
.venv/bin/pytest
```

Сбор состава релиза (M1, read-only, фазы Ф1–Ф2):

```bash
.venv/bin/python -m auto_release.orchestrator.compose
# отчёт: var/compose-<timestamp>.md, манифест в БД (release/release_item)
# --skip-db — без сохранения, --skip-sync — без fetch клонов
```

Секреты — только в `.env` (не коммитится). Postgres проекта — 127.0.0.1:5434
(кластеры 5432/5433 заняты другими проектами, не трогать).
