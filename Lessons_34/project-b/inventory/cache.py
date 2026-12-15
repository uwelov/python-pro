"""Cache helpers: per-book availability and the analytics summary."""

from __future__ import annotations

from collections.abc import Iterable

from django.conf import settings
from django.core.cache import cache

AVAILABILITY_KEY = "stock:availability:{book_id}"
ANALYTICS_KEY = "analytics:summary"


def availability_key(book_id: int) -> str:
    return AVAILABILITY_KEY.format(book_id=book_id)


def get_availability_many(book_ids: Iterable[int]) -> dict[int, dict]:
    """Returns {book_id: payload} for the ids found in the cache (one round trip)."""
    ids = list(book_ids)
    found = cache.get_many([availability_key(i) for i in ids])
    return {i: found[availability_key(i)] for i in ids if availability_key(i) in found}


def set_availability_many(payloads: dict[int, dict]) -> None:
    cache.set_many({availability_key(i): p for i, p in payloads.items()}, timeout=settings.AVAILABILITY_CACHE_TTL)


def invalidate(book_ids: Iterable[int]) -> None:
    """Drops cached availability for the books and the analytics summary."""
    cache.delete_many([availability_key(i) for i in book_ids] + [ANALYTICS_KEY])
