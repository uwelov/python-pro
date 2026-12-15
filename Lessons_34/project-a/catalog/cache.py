"""Каталог: версії кешу, view cache і low-level cache для деталей книг.

Зміна версії робить старі ключі недоступними без cache.clear(), яке також
видалило б сесії та лічильники DRF throttling. Старі ключі видаляються за TTL.
"""

from __future__ import annotations

from functools import wraps

from asgiref.sync import iscoroutinefunction, sync_to_async
from django.core.cache import cache
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import cache_page

CATALOG_VERSION_KEY = "catalog:revision"
BOOK_DETAIL_TTL = 300


def get_catalog_version() -> int:
    """Одна версія для view-, fragment- та low-level кешу."""
    revision = cache.get(CATALOG_VERSION_KEY)
    if revision is None:
        cache.add(CATALOG_VERSION_KEY, 1, timeout=None)
        revision = cache.get(CATALOG_VERSION_KEY, 1)
    return int(revision)


def invalidate_catalog_cache() -> None:
    """Публікує нову версію каталогу; не зачіпає чужі ключі Redis."""
    cache.add(CATALOG_VERSION_KEY, 1, timeout=None)
    try:
        cache.incr(CATALOG_VERSION_KEY)
    except ValueError:
        # Ключ міг зникнути через одночасне очищення/рестарт Redis.
        cache.set(CATALOG_VERSION_KEY, 2, timeout=None)


def catalog_cache_page(timeout: int, *, key_prefix: str):
    """Per-view cache для ПУБЛІЧНИХ відповідей із signal-based invalidation.

    Не застосовувати до HTML з user/cart/CSRF або приватних API: для них
    загальний view cache міг би видати персональні дані іншому користувачеві.
    """
    def decorator(view):
        if iscoroutinefunction(view):
            @wraps(view)
            async def wrapped(request, *args, **kwargs):
                revision = await sync_to_async(get_catalog_version)()
                cached = cache_page(timeout, key_prefix=f"{key_prefix}:v{revision}")(view)
                return await cached(request, *args, **kwargs)
        else:
            @wraps(view)
            def wrapped(request, *args, **kwargs):
                revision = get_catalog_version()
                cached = cache_page(timeout, key_prefix=f"{key_prefix}:v{revision}")(view)
                return cached(request, *args, **kwargs)
        return wrapped
    return decorator


def get_cached_book(pk: int):
    """Low-level cache Django Book з уже завантаженими категорією й автором."""
    from .models import Book

    key = f"catalog:book:{pk}:v{get_catalog_version()}"
    return cache.get_or_set(
        key,
        lambda: get_object_or_404(Book.objects.select_related("category", "created_by"), pk=pk),
        timeout=BOOK_DETAIL_TTL,
    )
