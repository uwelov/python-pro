"""Пагінація API: 20 елементів на сторінку."""

from __future__ import annotations

from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """Сторінкова пагінація: за замовчуванням 20 елементів, `?page_size=` — до 100.

    Відповідь: `{"count", "next", "previous", "results"}`.
    """

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100
