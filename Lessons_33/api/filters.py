"""Фільтри django-filter для списків книг і замовлень."""

from __future__ import annotations

import django_filters

from catalog.models import Book
from orders.models import Order


class BookFilter(django_filters.FilterSet):
    """Фільтри каталогу: `?category=<slug>`, `?price_min=`, `?price_max=`, `?in_stock=`, `?author=`."""

    category = django_filters.CharFilter(field_name="category__slug", help_text="Slug категорії")
    category_id = django_filters.NumberFilter(field_name="category_id")
    author = django_filters.CharFilter(field_name="author", lookup_expr="icontains")
    price_min = django_filters.NumberFilter(field_name="price", lookup_expr="gte")
    price_max = django_filters.NumberFilter(field_name="price", lookup_expr="lte")
    in_stock = django_filters.BooleanFilter(method="filter_in_stock", help_text="true — є на складі, false — немає")

    class Meta:
        model = Book
        fields = ["category", "category_id", "author", "price_min", "price_max", "in_stock"]

    def filter_in_stock(self, queryset, name, value):
        """true -> stock > 0; false -> stock = 0."""
        return queryset.filter(stock__gt=0) if value else queryset.filter(stock=0)


class OrderFilter(django_filters.FilterSet):
    """Фільтри замовлень: `?status=`, `?created_after=`, `?created_before=` (дата YYYY-MM-DD)."""

    created_after = django_filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    created_before = django_filters.DateFilter(field_name="created_at", lookup_expr="date__lte")

    class Meta:
        model = Order
        fields = ["status", "created_after", "created_before"]
