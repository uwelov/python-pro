# Bookstore Platform — ProjectA (магазин) + ProjectB (склад)

Два незалежні Django-проєкти, що спілкуються по REST API (JWT):

| | ProjectA — `project-a/` | ProjectB — `project-b/` |
|---|---|---|
| Роль | інтернет-магазин книг (код з попередніх ДЗ) | складський сервіс: залишки, резервації, аналітика |
| Порт (NGINX) | `:8000` | `:8001` |
| БД / Redis | PostgreSQL `bookstore`, Redis DB 0/1/2 | PostgreSQL `warehouse`, Redis DB 3/4/5 |
| Swagger | `/api/docs/` | `/api/docs/` |

Обидва: Django ≥ 5.1 (перевірено на 6.1.4), DRF, PostgreSQL, Redis, Celery (+ beat), Gunicorn, NGINX, Docker Compose,
Custom User Model, групи й права, CBV з наслідуванням, JWT, i18n (uk + en), кеш, Sentry, pytest-покриття ≥ 70 %.

## Архітектура

```mermaid
flowchart LR
    user([Покупець / браузер])
    staff([Працівник складу])
    subgraph edge[NGINX]
        n8000[":8000"]
        n8001[":8001"]
    end
    subgraph A[ProjectA — магазин]
        webA[Gunicorn + Django/DRF]
        celA[Celery worker + beat]
    end
    subgraph B[ProjectB — склад]
        webB[Gunicorn + Django/DRF]
        celB[Celery worker + beat]
    end
    pg[(PostgreSQL<br/>bookstore | warehouse)]
    redis[(Redis<br/>cache · broker · results)]
    stripe[[Stripe]]
    sentry[[Sentry]]

    user --> n8000 --> webA
    staff --> n8001 --> webB
    webA --> pg
    webB --> pg
    webA & celA & webB & celB --> redis
    webA --> stripe
    celA -- "JWT · reserve / commit / release<br/>GET availability" --> webB
    celB -. "JWT · GET /api/v1/books/ (синхронізація назв)" .-> webA
    webA & celA & webB & celB -.-> sentry
```

### Потік замовлення

```mermaid
sequenceDiagram
    participant C as Покупець
    participant A as ProjectA
    participant Q as Celery (A)
    participant B as ProjectB
    C->>A: POST /orders (оформлення)
    A->>A: транзакція: Order + Book.stock (select_for_update)
    A-->>C: 201 (замовлення створено, не чекаємо склад)
    A->>Q: on_commit → sync_order_with_warehouse
    Q->>B: POST /api/v1/reservations/ {order_id, lines}
    B-->>Q: 201 | 409 insufficient_stock
    C->>A: оплата Stripe → webhook
    A->>Q: sync_order_with_warehouse
    Q->>B: reserve (ідемпотентно) + POST …/commit/
    Note over A,B: скасування/протермінування → POST …/release/
```

### Ключові рішення

* **Окремі БД, зв'язок лише через API.** `book_id` у B — просто число (ID книги в A), без FK між базами.
* **Склад не блокує оформлення замовлення.** A резервує локально (`Book.stock`, як і раніше), а B отримує
  подію асинхронно через Celery. Недоступний склад ≠ недоступний магазин.
* **Одна ідемпотентна задача** `orders.sync_order_with_warehouse` приводить B у відповідність до *поточного*
  стану замовлення (`pending → reserve`, `paid → reserve + commit`, `cancelled → release`). Порядок подій не важливий,
  повтор безпечний (B ідемпотентний за `order_id`).
* **Error handling A → B** (`orders/warehouse.py`): таймаути `(3.05 с, 5 с)`; мережа/5xx/429 → `WarehouseUnavailable`
  (Celery повторює з експоненційним backoff, `WAREHOUSE_SYNC_MAX_RETRIES`); 400/409/422 → `WarehouseRejected`
  (без повторів, `warehouse_status=failed` + `logger.error` → Sentry); 401 → один повторний логін.
  Beat-задача `orders.reconcile_warehouse` повертає в роботу «завислі» `pending` та `failed: unavailable`.
* **Деградація.** `GET /api/v1/books/{id}/availability/` бере дані зі складу (кеш 30 с), а якщо склад лежить —
  віддає локальний залишок із `"source": "local"`.
* **Трасування.** Кожен міжсервісний запит несе `X-Request-ID`; NGINX і middleware обох проєктів логують його.
* **Режим сумісності.** `WAREHOUSE_ENABLED=False` (типово) — ProjectA працює рівно як раніше. Замовлення, створені
  до підключення складу, не синхронізуються (`warehouse_status=disabled`).

## Запуск

```bash
cp .env.example .env     # замініть усі change-me (A_SECRET_KEY, B_SECRET_KEY, паролі БД, SERVICE_PASSWORD ≥ 12 символів)
docker compose up --build
```

| URL | Що |
|---|---|
| http://localhost:8000 | магазин; Swagger `/api/docs/`, ReDoc `/api/redoc/` |
| http://localhost:8001 | склад (потрібен логін); Swagger `/api/docs/` |

Стек сам: чекає на PostgreSQL → мігрує → збирає статику → створює групи → створює сервісний акаунт у B
(`SERVICE_USER`/`SERVICE_PASSWORD`) — саме ним A ходить у B. Адмін-акаунти: `DJANGO_SUPERUSER_*` у `.env`.

Перші кроки: у B створіть позиції (UI `/stock/new/`, адмінка або `POST /api/v1/stock/`) або виконайте
`docker compose exec celery-b python -c "from inventory.tasks import sync_catalog_task as t; print(t())"` — B
підтягне книги з каталогу A. Перевірка: `./scripts/smoke.sh`.

Без Docker (SQLite, Celery eager) кожен проєкт запускається окремо: `cd project-b && cp .env.example .env && python manage.py migrate && python manage.py runserver 8001`.

## API ProjectB (коротко; повна документація — Swagger)

| Метод | Шлях | Права |
|---|---|---|
| POST | `/api/auth/token/` (+ `refresh/`, `verify/`, `blacklist/`) | — |
| GET/POST/PATCH/DELETE | `/api/v1/stock/` | читання `view_stockitem`; запис — менеджери |
| POST | `/api/v1/stock/{id}/receive/` | `receive_stock` |
| GET | `/api/v1/stock/availability/?book_ids=1,2,3` (кеш) | `view_stockitem` |
| POST | `/api/v1/reservations/` — 201 / 200 (ідемпотентно) / 409 `insufficient_stock` / 422 `unknown_book` | `manage_reservations` |
| POST | `/api/v1/reservations/{order_id}/commit/` · `/release/` | `manage_reservations` |
| GET | `/api/v1/analytics/summary/` (кеш 60 с) | `view_stockitem` |

Групи (`manage.py setup_groups`): **Warehouse Managers** (повний доступ), **Warehouse Operators** (перегляд + приймання),
**Service Clients** (перегляд залишків + життєвий цикл резервацій — для ProjectA).
Помилки мають єдиний формат `{"detail", "code", ...}`.

## Тести

```bash
cd project-a && pip install -r requirements-dev.txt && pytest     # 514 тестів, покриття ≈ 93 %
cd project-b && pip install -r requirements-dev.txt && pytest     # 116 тестів, покриття ≈ 96 %
```

`pytest.ini` обох проєктів падає при покритті < 70 %. Є unit-, API- та інтеграційні тести; HTTP між сервісами у
тестах A мокається (`responses`), а контракт B перевіряється його власними API-тестами.

## CI/CD (`.github/workflows/`)

* `ci.yml`: lint (критичні помилки flake8) → тести A і B (SQLite, coverage ≥ 70 %, `makemigrations --check`) →
  тести на PostgreSQL + Redis → `docker compose up --wait` + `scripts/smoke.sh` → публікація образів у GHCR (лише `main`).
* `deploy.yml`: після зеленого CI копіює compose-файли на сервер по SSH і виконує
  `docker compose -f docker-compose.yml -f docker-compose.prod.yml pull && up -d --wait`.
  Секрети: `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_PATH`. На сервері в `.env`: `DJANGO_ENV=production`,
  реальні `*_ALLOWED_HOSTS`, `*_CSRF_TRUSTED_ORIGINS`, `*_SENTRY_DSN`. HTTPS термінуйте перед NGINX (Caddy/Traefik/LB).
  Внутрішній трафік A↔B іде по HTTP усередині Docker-мережі, тому `SECURE_SSL_REDIRECT` лишається `False`, а редірект на HTTPS робить edge.

## Моніторинг і логи

Sentry: `A_SENTRY_DSN`, `B_SENTRY_DSN` (Django + Celery інтеграції, `send_default_pii=False`). У Sentry потрапляють
необроблені винятки та `logger.error` (відмова складу, вичерпані ретраї). Логи — у stdout контейнерів:
`docker compose logs -f web-a celery-a web-b celery-b`.

## Структура

```
project-a/   магазин (accounts, catalog, orders, api, config) + orders/warehouse.py, orders/tasks.py (інтеграція)
project-b/   склад: accounts (User, групи), inventory (models, services, analytics, clients, tasks, UI), api, config, locale
nginx/  scripts/  docker-compose.yml  docker-compose.prod.yml  .env.example  .github/workflows/
```

## Відомі обмеження

* Інтеграція — eventual consistency: A не чекає відповіді складу, тож B може відхилити замовлення, яке A уже прийняв
  (`warehouse_status=failed`, видно в адмінці A та в Sentry) — це рішення для людини.
* Circuit breaker немає: при падінні B кожна задача робить обмежену кількість ретраїв із backoff.
* Опціональний SPA-фронтенд (React/Vue) не реалізовано; обидва сервіси мають Bootstrap-інтерфейс (A — магазин, B — панель складу).
