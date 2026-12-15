# Завдання: Redis cache, Celery/Beat, NGINX/Gunicorn, Sentry

## Що реалізовано

| Вимога | Де реалізовано | Деталі |
|---|---|---|
| Redis cache | `config/settings.py`, `catalog/cache.py` | Redis DB `/1`, Django `RedisCache`, TTL; без Redis — `LocMemCache` |
| View cache | `catalog/async_views.py` | Публічні `/api/categories/` (300 c) та `/api/stats/` (60 c); декоратор з версією каталогу |
| Template fragments | `catalog/templates/catalog/book_list.html`, `category_list.html` | `{% cache %}` для списків/фільтра категорій; враховує мову, вибрану категорію, версію каталогу |
| Low-level cache | `catalog/cache.py`, `catalog/views.py` | Деталі `Book`, TTL 300 c; попередньо вибрано `category`, `created_by` |
| Cache invalidation | `catalog/signals.py`, `catalog/apps.py` | `post_save`/`post_delete` моделей `Book` і `Category`; інвалідація тільки після `transaction.on_commit()` |
| Celery + broker | `config/celery.py`, `config/settings.py`, `config/__init__.py` | Redis broker `/0`, Redis results `/2`, tasks виявляються автоматично |
| Email task | `orders/tasks.py`, `orders/services.py`, `orders/views.py` | Листи надсилаються через `.delay()`, після commit, або після створення Stripe-сесії |
| Звіт | `catalog/tasks.py` | CSV-звіт про книги, ціни та залишки. Безпечне збереження у `reports_volume` |
| Sessions | `config/tasks.py` | Django `clearsessions` через Celery |
| Celery Beat | `config/settings.py` | Раз на 10 хв — скасування прострочених замовлень; щодня о 02:00 UTC — CSV; о 03:00 UTC — очищення сесій |
| NGINX | `nginx/default.conf`, `docker-compose.yml` | Reverse proxy `/` -> `web:8000`; `/static/` — прямо зі спільного `static_volume` |
| Gunicorn | `Dockerfile` | Gunicorn + `uvicorn_worker.UvicornWorker` (ASGI, зберігає async views) |
| Sentry | `config/settings.py`, `.env.example` | Ініціалізація за `SENTRY_DSN`, Django + Celery інтеграції; PII вимкнено |
| Тести | `tests/unit/test_cache_celery.py` | Перевірки ключових механізмів (потребують встановлених Python-залежностей) |

### Чому не кешується ціла сторінка каталогу

Заголовок сайту містить **ім'я користувача, права, кошик, повідомлення, CSRF**. Глобальний `@cache_page` на HTML міг би видати ці дані іншому користувачеві. Натомість full-view кеш застосований **лише до публічних JSON-відповідей**, шаблонні фрагменти — до безпечних категорій, а деталі книг — через low-level кеш. Приватні API і сторінки замовлень не кешуються.

Всі три види кешу використовують одну ревізію. Зміна книги/категорії після commit збільшує ревізію; старі ключі перестають використовуватися й зникають після TTL. `cache.clear()` у production **не викликаємо** (зберігаємо сесії та DRF throttling). Операції `QuerySet.update()`/`bulk_update()` не надсилають Django-сигнали — після них потрібно викликати `invalidate_catalog_cache()` вручну (або змінювати модель через `.save()`).

## Запуск у Docker

Вимоги: Docker Engine / Docker Desktop з Docker Compose.

1. У корені проєкту має бути `.env` (є в переданому проєкті). Якщо створюєте з нуля, скопіюйте `.env.example` у `.env`, задайте `SECRET_KEY`, `POSTGRES_PASSWORD`, а для реальної пошти — `EMAIL_HOST` тощо.
2. Для production виставте `DEBUG=False`, коректні `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` (якщо HTTPS/домен), секрети. Для HTTPS потрібен TLS-термінатор/сертифікат поза базовим прикладом (NGINX зараз приймає HTTP).
3. Виконайте:

```bash
docker compose up --build -d
docker compose ps
docker compose logs -f web celery celery-beat nginx
```

Сайт: **http://localhost:8000/**; `http://localhost:8000/admin/`; `http://localhost:8000/health/`.

Сервіси:

- `db` — PostgreSQL 16, volume `postgres_data`.
- `redis` — Redis 7, volume `redis_data`; кеш `/1`, брокер `/0`, результати Celery `/2`.
- `web` — Gunicorn ASGI на внутрішньому порту 8000, міграції/`collectstatic`/групи запускає entrypoint.
- `celery` — worker (ніяких міграцій паралельно з `web`).
- `celery-beat` — один планувальник, volume `celerybeat_volume` (не запускайте декілька копій Beat).
- `nginx` — **єдиний** публічний порт `8000:80`, читає `static_volume` тільки для читання.

`stale_orders` з попереднього `docker-compose.yml` прибрано — його функцію замінено на `orders.cancel_stale_orders` в Celery Beat. Дані старих named volumes зберігаються при звичайному `docker compose down`.

### Перевірка статичних файлів

```bash
docker compose exec web python manage.py collectstatic --noinput
docker compose exec web ls /app/staticfiles/css/
curl -I http://localhost:8000/static/css/project.css
```

Запит `/static/` не проходить через Django — NGINX бере його зі `static_volume`. `STATIC_URL='/static/'`, `ManifestStaticFilesStorage` для хешованих імен при `DEBUG=False` (у DEBUG — звичайне сховище, щоб працювати без manifest). CDN Bootstrap у `base.html` є зовнішньою залежністю, NGINX обслуговує тільки локальні static-файли.

## Перевірка Celery і періодичних завдань

```bash
# Список завдань worker:
docker compose exec celery celery -A config inspect registered

# Поставити генерацію CSV-звіту в чергу:
docker compose exec web python manage.py shell -c "from catalog.tasks import generate_catalog_report; print(generate_catalog_report.delay().id)"

# Готові звіти (створюються у volume після виконання worker):
docker compose exec web ls -l /app/generated_reports/

# Поставити очищення сесій у чергу:
docker compose exec web python manage.py shell -c "from config.tasks import cleanup_expired_sessions; print(cleanup_expired_sessions.delay().id)"

# Ручний запуск штатного очищення прострочених замовлень через Celery:
docker compose exec web python manage.py shell -c "from orders.tasks import cancel_stale_orders_task; print(cancel_stale_orders_task.delay().id)"
```

CSV генерується в `/app/generated_reports/catalog_YYYYMMDD_HHMMSS_<id>.csv` в shared `reports_volume`; звіти **не публікуються** через `/static/` з міркувань безпеки. За потреби скопіюйте файл з контейнера за допомогою `docker compose cp web:/app/generated_reports/<filename>.csv ./<filename>.csv`.

Celery Beat планує:

- `orders.cancel_stale_orders` кожні **600 секунд**, як колишній `stale_orders` сервіс;
- `catalog.generate_catalog_report` щодня о **02:00 UTC**;
- `config.cleanup_expired_sessions` щодня о **03:00 UTC**.

Пошта виконується worker після `on_commit` (або після Stripe Checkout Session), тож SMTP не затримує HTTP-відповідь. Мова `uk`/`en` передається разом із задачею і відновлюється в worker. Якщо `EMAIL_HOST` не вказано, лист виводиться в **`docker compose logs celery`** (консольний mail backend, жодних справжніх листів). Для зовнішнього SMTP введіть коректні `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`. У разі тимчасових SMTP-помилок Celery повторить завдання до 3 разів; для критичної доставки варто додати ідемпотентність на рівні повідомлень.

## Перевірка кешування

```bash
# Статистика — public view cache:
curl http://localhost:8000/api/stats/

# Показати версію (інвалідується сигналами):
docker compose exec web python manage.py shell -c "from catalog.cache import get_catalog_version; print(get_catalog_version())"

# Змінити книгу через адмінку або Django ORM `book.save()` і повторити команду:
docker compose exec web python manage.py shell -c "from catalog.cache import get_catalog_version; print(get_catalog_version())"
```

Після `Book.save()` чи `Category.save()` та успішного commit ревізія має збільшитися. Видалення теж інвалідує кеш. Відповідь статистики, категорії, категоріальні фрагменти й low-level деталі книги почнуть використовувати нову версію.

## Sentry

1. Створіть проєкт Django/Python у Sentry.
2. Додайте до `.env` (не публікуйте секрети):

```dotenv
SENTRY_DSN=https://YOUR_PUBLIC_KEY@YOUR_SENTRY_HOST/YOUR_PROJECT_ID
SENTRY_ENVIRONMENT=production
SENTRY_TRACES_SAMPLE_RATE=0.1
```

3. Перезапустіть `web` і `celery`. Без `SENTRY_DSN` SDK не надсилає подій. `send_default_pii=False`; у тестах Sentry вимкнено. Перевіряйте захист персональних даних перед увімкненням у production.

## Автоматизовані тести

```bash
# Локально (потрібні Python-залежності і DB_ENGINE=sqlite для SQLite):
pip install -r requirements-dev.txt
pytest tests/unit/test_cache_celery.py --no-cov -q
pytest --no-cov -q

# Або в Docker (коли створюєте образ з залежностями тестування):
INSTALL_DEV=true docker compose build web
# У контейнері TESTING перемикає Celery на eager та кеш на LocMem; Redis не потрібен для unit-тестів.
docker compose run --rm --no-deps -e DB_ENGINE=sqlite -e REDIS_URL= -e CELERY_TASK_ALWAYS_EAGER=true --entrypoint pytest web tests/unit/test_cache_celery.py --no-cov -q
```

**Обмеження:** ці тести перевіряють код і функції всередині Django, а не фактичну доставку задач у Redis/SMTP або роботу контейнерів. Інтеграційні перевірки Docker, статики та Sentry виконуються окремими командами вище.
