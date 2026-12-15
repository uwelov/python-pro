"""Demo stock for local runs."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from inventory.models import StockItem


class Command(BaseCommand):
    help = "Create demo stock items (book ids 1..N must exist in ProjectA, or run sync_catalog)."

    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=10)

    def handle(self, *args, count, **options):
        made = 0
        for book_id in range(1, count + 1):
            _, created = StockItem.objects.get_or_create(
                book_id=book_id,
                defaults={"title": f"Demo book {book_id}", "quantity_on_hand": 20, "location": f"A-{book_id:02d}"},
            )
            made += created
        self.stdout.write(self.style.SUCCESS(f"{made} stock items created."))
