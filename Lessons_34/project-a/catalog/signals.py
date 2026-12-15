"""Інвалідація кешу каталогу після успішного commit у базі даних."""

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .cache import invalidate_catalog_cache
from .models import Book, Category


def _invalidate_after_commit(using: str) -> None:
    # Без цього при rollback кеш показував би дані від скасованої транзакції.
    transaction.on_commit(invalidate_catalog_cache, using=using)


@receiver(post_save, sender=Book, dispatch_uid="catalog.book.saved.invalidate")
@receiver(post_delete, sender=Book, dispatch_uid="catalog.book.deleted.invalidate")
def book_changed(sender, instance, using, **kwargs):
    _invalidate_after_commit(using)


@receiver(post_save, sender=Category, dispatch_uid="catalog.category.saved.invalidate")
@receiver(post_delete, sender=Category, dispatch_uid="catalog.category.deleted.invalidate")
def category_changed(sender, instance, using, **kwargs):
    _invalidate_after_commit(using)
