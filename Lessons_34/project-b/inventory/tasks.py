"""Celery tasks of the warehouse service."""

from __future__ import annotations

import logging

from celery import shared_task

from . import services
from .clients import BookstoreClient, BookstoreUnavailable
from .models import StockItem

logger = logging.getLogger(__name__)


@shared_task(name="inventory.expire_reservations")
def expire_reservations_task() -> int:
    """Beat: every minute releases reservations that outlived their TTL."""
    return services.expire_reservations()


@shared_task(name="inventory.low_stock_report")
def low_stock_report_task() -> list[dict]:
    """Beat: daily. Logs a warning (-> Sentry breadcrumb / log alert) for items to re-order."""
    from .analytics import build_summary

    low = build_summary()["low_stock"]
    for row in low:
        logger.warning("LOW STOCK: book %s '%s' available=%s reorder_level=%s",
                       row["book_id"], row["title"], row["available"], row["reorder_level"])
    return low


@shared_task(
    name="inventory.sync_catalog",
    autoretry_for=(BookstoreUnavailable,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    retry_kwargs={"max_retries": 5},
)
def sync_catalog_task(create_missing: bool = True) -> dict:
    """Pulls titles from ProjectA's catalog API (B -> A).

    * known items get their ``title`` refreshed;
    * unknown books are registered with zero stock when ``create_missing`` is true.
    """
    client = BookstoreClient()
    created = updated = 0
    known = {item.book_id: item for item in StockItem.objects.all()}
    for book in client.iter_books():
        item = known.get(book["id"])
        if item is None:
            if create_missing:
                StockItem.objects.create(book_id=book["id"], title=book["title"][:255])
                created += 1
        elif item.title != book["title"]:
            item.title = book["title"][:255]
            item.save(update_fields=["title", "updated_at"])
            updated += 1
    logger.info("Catalog sync finished: %d created, %d updated", created, updated)
    return {"created": created, "updated": updated}
