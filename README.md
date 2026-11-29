# Logging Module

Підсистема збору логів: приймання (HTTP API + імпорт файлів) → парсинг (JSON / текст за шаблоном) → валідація →
запис у PostgreSQL → веб-перегляд із пошуком, фільтрами, сортуванням, пагінацією → експорт CSV/JSON.

```
Demo Service A (JSON) ─┐
Demo Service B (text) ─┼─► Logging Module (FastAPI) ─► PostgreSQL
Імпорт файлів ─────────┘        │
                                └─► Web UI /ui, API /api/v1, експорт
```

## Швидкий старт (Docker)
```bash
cp .env.example .env        # змініть паролі й ключі
docker compose up --build
```
- Інтерфейс: http://localhost:8000/ui/ (введіть `READ_API_KEY` з `.env`)
- Swagger: http://localhost:8000/docs, health: http://localhost:8000/health
- Демо-сервіси `orders-service` (JSON) і `payments-service` (текст) починають надсилати логи автоматично;
  частина записів навмисно некоректна, а в одному рядку є `password=…`, щоб показати обробку помилок і маскування.

Приклади:
```bash
curl -X POST localhost:8000/api/v1/logs -H "X-API-Key: $INGEST_API_KEY" -H "Content-Type: application/json" \
  -d '{"timestamp":"2026-11-28T10:00:00Z","level":"error","source":"my-app","message":"Щось зламалось","code":500}'

INGEST_API_KEY=... python scripts/import_file.py samples/app.log --source billing-app
INGEST_API_KEY=... python scripts/import_file.py samples/app.json
curl -H "X-API-Key: $READ_API_KEY" "localhost:8000/api/v1/logs/export?format=csv&level=ERROR" -o errors.csv
```

## Локальна розробка та тести
```bash
pip install -r requirements-dev.txt
pytest                                   # без БД: використовується in-memory сховище
TEST_DATABASE_URL=postgresql://logs:pw@localhost:5432/logs pytest tests/test_pg_repository.py   # з PostgreSQL
python scripts/load_test.py --threads 8 --batches 50 --batch-size 200      # навантаження (потрібен запущений стенд)
```

## Структура
| Шлях | Зміст |
|---|---|
| `app/parsers/` | JSON- і текстовий парсери, реєстр форматів |
| `app/ingest.py` | парсинг → валідація → маскування → запис |
| `app/sanitize.py` | маскування паролів і токенів |
| `app/repository.py`, `app/pg_repository.py` | інтерфейс сховища, in-memory та PostgreSQL |
| `app/export.py` | потоковий експорт CSV/JSON |
| `app/main.py`, `app/security.py` | API, автентифікація, політика зберігання |
| `app/static/` | веб-інтерфейс (HTML/CSS/JS) |
| `demo_services/` | два тестові сервіси та клієнт із буферизацією й повторами |
| `docs/SPEC.md` | формат запису, правила парсингу, політика зберігання, параметри експорту, безпека |

Повна специфікація: [docs/SPEC.md](docs/SPEC.md).
