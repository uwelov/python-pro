"""Read-only analytics for the dashboard and ``/api/v1/analytics/summary/`` (cached)."""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db.models import Count, F, Sum
from django.utils import timezone

from . import cache as stock_cache
from .models import Reservation, StockItem, StockMovement


def build_summary() -> dict:
    """Totals, low-stock list, reservation counters and 7-day movement volumes."""
    totals = StockItem.objects.aggregate(items=Count("id"), on_hand=Sum("quantity_on_hand"), reserved=Sum("quantity_reserved"))
    low = list(
        StockItem.objects.annotate(avail=F("quantity_on_hand") - F("quantity_reserved"))
        .filter(avail__lte=F("reorder_level")).order_by("avail", "book_id")
        .values("book_id", "title", "avail", "reorder_level")[:20]
    )
    by_status = dict(Reservation.objects.values_list("status").annotate(n=Count("id")))
    since = timezone.now() - timedelta(days=7)
    movements = {
        row["kind"]: row["total"]
        for row in StockMovement.objects.filter(created_at__gte=since).values("kind").annotate(total=Count("id"))
    }
    return {
        "generated_at": timezone.now().isoformat(),
        "items": totals["items"] or 0,
        "units_on_hand": totals["on_hand"] or 0,
        "units_reserved": totals["reserved"] or 0,
        "units_available": (totals["on_hand"] or 0) - (totals["reserved"] or 0),
        "low_stock": [
            {"book_id": r["book_id"], "title": r["title"], "available": r["avail"], "reorder_level": r["reorder_level"]} for r in low
        ],
        "reservations": {s.value: by_status.get(s.value, 0) for s in Reservation.Status},
        "movements_last_7_days": movements,
    }


def get_summary() -> dict:
    summary = cache.get(stock_cache.ANALYTICS_KEY)
    if summary is None:
        summary = build_summary()
        cache.set(stock_cache.ANALYTICS_KEY, summary, timeout=settings.ANALYTICS_CACHE_TTL)
    return summary
