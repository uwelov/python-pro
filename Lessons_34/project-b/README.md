# ProjectB — Warehouse service

Складський сервіс платформи (див. кореневий `../README.md`: архітектура, запуск, CI/CD).

* `accounts` — власний `User` (+ `is_service_account`), групи й права (`accounts/permissions_config.py`), команди
  `setup_groups`, `create_service_account`.
* `inventory` — `StockItem`, `Reservation(+Line)`, `StockMovement` (аудит); `services.py` — вся бізнес-логіка в
  транзакціях з `select_for_update`; `analytics.py`; `clients.py` — клієнт A (синхронізація каталогу);
  `tasks.py` — Celery: `expire_reservations` (щохвилини), `low_stock_report` (щодня), `sync_catalog` (щогодини);
  `views.py` — Bootstrap UI (CBV: `WarehouseAccessMixin` → Dashboard/List/Detail/Create/Update/Receive).
* `api` — DRF + JWT + drf-spectacular (`/api/docs/`).
* i18n: англійська (джерело) + українська; `python locale/build_translations.py` перебудовує `.po/.mo` без GNU gettext
  і падає, якщо в коді з'явився неперекладений рядок.

```bash
pip install -r requirements-dev.txt && pytest
```
