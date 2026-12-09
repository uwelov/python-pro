"""Асинхронний CSV-звіт про залишки та вартість книг у каталозі."""

from __future__ import annotations

import csv
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from celery import shared_task
from django.conf import settings

from .models import Book


@shared_task(name="catalog.generate_catalog_report")
def generate_catalog_report() -> str:
    """Зберігає CSV у REPORTS_DIR, повертає шлях до готового звіту.

    Сервіс Celery має запис у reports_volume. Файл НЕ віддається через
    публічний /static/ — ціни/залишки можуть бути внутрішніми даними.
    """
    folder = Path(settings.REPORTS_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"catalog_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}_{uuid4().hex[:8]}.csv"
    target = folder / filename
    temporary = folder / f".{filename}.tmp"
    try:
        with temporary.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["ID", "Назва", "Автор", "Категорія", "Ціна (грн)", "Залишок"])
            for book in Book.objects.select_related("category").order_by("pk").iterator(chunk_size=500):
                writer.writerow([book.pk, book.title, book.author, book.category.name, book.price, book.stock])
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return str(target)
