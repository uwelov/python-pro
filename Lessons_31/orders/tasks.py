"""Фонові завдання замовлень: листи та закриття прострочених резервів."""

import logging
from datetime import timedelta
from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.utils import translation

from .emails import send_order_created_email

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
