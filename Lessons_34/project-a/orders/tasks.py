"""Фонові завдання замовлень: листи та закриття прострочених резервів."""

import logging
from datetime import timedelta
from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.utils import timezone, translation

from .emails import send_order_created_email
from .warehouse import WarehouseClient, WarehouseError, WarehouseNotFound, WarehouseRejected, WarehouseUnavailable

logger = logging.getLogger(__name__)


@shared_task(
    name="orders.send_order_created_email",
    autoretry_for=(OSError, ConnectionError, TimeoutError, SMTPException),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_order_created_email_task(order_id: int, language: str | None = None) -> bool:
    """Лист після commit з мовою користувача; SMTP-помилки можуть повторюватися."""
    with translation.override(language or settings.LANGUAGE_CODE):
        return send_order_created_email(order_id, raise_errors=True)


@shared_task(name="orders.cancel_stale_orders")
def cancel_stale_orders_task() -> int:
    """Знімає резерв із неоплачених замовлень за TTL Stripe + 10 хв."""
    from . import services

    minutes = settings.STRIPE_SESSION_TTL // 60 + 10
    return services.cancel_stale_orders(older_than=timedelta(minutes=minutes))


def queue_order_created_email(order_id: int) -> bool:
    """Ставить лист у чергу, не ламаючи вже створене замовлення при збої Redis.

    Повертає False, якщо брокер недоступний; проблему видно в логах/Sentry.
    """
    try:
        send_order_created_email_task.delay(order_id, language=translation.get_language())
    except Exception:  # noqa: BLE001 — замовлення вже закомічено
        logger.exception("Не вдалося поставити email для замовлення #%s в Celery", order_id)
        return False
    return True


# ------------------------------------------------------------ Інтеграція зі складом (ProjectB)

def _set_warehouse_status(order_id: int, status: str, error: str = "") -> None:
    """Пише стан синхронізації без збереження решти полів (замовлення могло змінитися паралельно)."""
    from django.utils import timezone

    from .models import Order

    Order.objects.filter(pk=order_id).update(warehouse_status=status, warehouse_error=error[:255], updated_at=timezone.now())


@shared_task(bind=True, name="orders.sync_order_with_warehouse", max_retries=6)
def sync_order_with_warehouse_task(self, order_id: int) -> str:
    """Приводить склад у відповідність до поточного стану замовлення. Ідемпотентна й не залежить від порядку.

    * очікує оплати  -> `reserve`;
    * оплачено       -> `reserve` (повернеться наявний резерв) + `commit`;
    * скасовано      -> `release` (немає резерву — нічого робити).

    Тому достатньо однієї задачі на будь-яку подію замовлення: навіть якщо «оплачено» обжене «створено»
    у черзі, результат той самий.

    Помилки: тимчасові (`WarehouseUnavailable`) — повтор із експоненційним backoff, після вичерпання спроб
    замовлення позначається `failed`; відмова по суті (нестача товару тощо) — `failed` одразу, без повторів.
    `logger.error` потрапляє в Sentry.
    """
    from .models import Order

    order = Order.objects.prefetch_related("items").filter(pk=order_id).first()
    if order is None or order.warehouse_status == Order.WarehouseStatus.DISABLED:
        return "skipped"

    lines = [(item.book_id, item.quantity) for item in order.items.all() if item.book_id]
    client = WarehouseClient()
    try:
        if order.status == Order.Status.CANCELLED:
            try:
                client.release(order.pk)
            except WarehouseNotFound:
                pass  # резерву не було — нічого знімати
            result = Order.WarehouseStatus.RELEASED
        elif not lines:
            result = Order.WarehouseStatus.DISABLED  # усі книги видалено з каталогу — резервувати нічого
        else:
            client.reserve(order.pk, lines)
            result = Order.WarehouseStatus.RESERVED
            if order.status == Order.Status.PAID:
                client.commit(order.pk)
                result = Order.WarehouseStatus.COMMITTED
    except WarehouseUnavailable as exc:
        limit = settings.WAREHOUSE_SYNC_MAX_RETRIES  # читаємо під час виконання: керується через env
        if self.request.retries >= limit:
            logger.error("Склад недоступний, замовлення #%s не синхронізовано після %s спроб: %s",
                         order_id, self.request.retries + 1, exc)
            _set_warehouse_status(order_id, Order.WarehouseStatus.FAILED, f"unavailable: {exc}")
            return "failed"
        raise self.retry(exc=exc, countdown=min(5 * 2 ** self.request.retries, 300), max_retries=limit)
    except (WarehouseRejected, WarehouseError) as exc:
        logger.error("Склад відмовив по замовленню #%s: %s (code=%s)", order_id, exc, getattr(exc, "code", ""))
        _set_warehouse_status(order_id, Order.WarehouseStatus.FAILED, f"{exc.code or 'error'}: {exc}")
        return "failed"

    _set_warehouse_status(order_id, result)
    logger.info("Замовлення #%s синхронізовано зі складом: %s", order_id, result)
    return str(result)


@shared_task(name="orders.reconcile_warehouse")
def reconcile_warehouse_task(older_than_minutes: int = 5, failed_older_than_minutes: int = 15) -> int:
    """Beat: повторно синхронізує замовлення, які не дійшли до складу з технічних причин.

    * `pending` довше за N хв — задача не була поставлена (напр. Redis лежав);
    * `failed` з помилкою «unavailable» довше за M хв — склад не відповідав усі спроби, тепер міг відновитися.
    Відмови по суті (нестача товару, невідома книга) НЕ повторюються: це рішення для людини в адмінці.
    """
    from django.db.models import Q

    from .models import Order

    now = timezone.now()
    stale_pending = Q(warehouse_status=Order.WarehouseStatus.PENDING, updated_at__lt=now - timedelta(minutes=older_than_minutes))
    transient_failed = Q(
        warehouse_status=Order.WarehouseStatus.FAILED, warehouse_error__startswith="unavailable",
        updated_at__lt=now - timedelta(minutes=failed_older_than_minutes),
    )
    ids = list(Order.objects.filter(stale_pending | transient_failed).values_list("pk", flat=True))
    for order_id in ids:
        queue_warehouse_sync(order_id)
    return len(ids)


def queue_warehouse_sync(order_id: int) -> bool:
    """Ставить синхронізацію у чергу, не ламаючи замовлення при збої брокера (див. `reconcile_warehouse`)."""
    try:
        sync_order_with_warehouse_task.delay(order_id)
    except Exception:  # noqa: BLE001 — замовлення вже закомічено
        logger.exception("Не вдалося поставити синхронізацію зі складом для замовлення #%s", order_id)
        return False
    return True
