"""Регресії для Redis cache invalidation, Celery tasks та планувальника Beat."""

import csv
from pathlib import Path
from unittest import mock

import pytest
from django.conf import settings
from django.core import mail
from django.urls import reverse

from catalog.cache import get_cached_book, get_catalog_version
from catalog.models import Book
from catalog.tasks import generate_catalog_report
from config.tasks import cleanup_expired_sessions
from orders.tasks import cancel_stale_orders_task, queue_order_created_email, send_order_created_email_task
from tests.factories import BookFactory, OrderFactory

pytestmark = pytest.mark.django_db


def test_catalog_book_low_level_cache_updates_after_commit(book, django_capture_on_commit_callbacks):
    cached = get_cached_book(book.pk)
    assert get_cached_book(book.pk).title == cached.title
    before = get_catalog_version()

    with django_capture_on_commit_callbacks(execute=True):
        book.title = "Оновлена книга"
        book.save(update_fields=["title"])

    assert get_catalog_version() > before
    assert get_cached_book(book.pk).title == "Оновлена книга"
    assert cached.title != "Оновлена книга"


def test_failed_transaction_does_not_invalidate_cache(book, django_capture_on_commit_callbacks):
    before = get_catalog_version()
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        book.stock = 1
        book.save(update_fields=["stock"])
    assert callbacks  # є on_commit, але commit (імітація) не відбувся
    assert get_catalog_version() == before


def test_category_signal_invalidates_view_cache(client, category, django_capture_on_commit_callbacks):
    url = reverse("catalog:api-category-list")
    initial = client.get(url)
    assert initial.status_code == 200
    assert initial.json()[0]["book_count"] == 0

    with django_capture_on_commit_callbacks(execute=True):
        BookFactory(category=category)

    assert client.get(url).json()[0]["book_count"] == 1


def test_catalog_stats_view_cache_invalidated(client, django_capture_on_commit_callbacks, category):
    url = reverse("catalog:api-stats")
    initial = client.get(url)
    assert initial.status_code == 200
    count = initial.json()["books"]
    with django_capture_on_commit_callbacks(execute=True):
        BookFactory(category=category)
    assert client.get(url).json()["books"] == count + 1


def test_catalog_fragments_and_detail_follow_new_version(client, category, django_capture_on_commit_callbacks):
    categories_url = reverse("catalog:category-list")
    assert "(1)" not in client.get(categories_url).content.decode()
    with django_capture_on_commit_callbacks(execute=True):
        book = BookFactory(category=category, title="Початок")
    assert "1</span>" in client.get(categories_url).content.decode()

    detail_url = book.get_absolute_url()
    assert "Початок" in client.get(detail_url).content.decode()
    with django_capture_on_commit_callbacks(execute=True):
        book.title = "Кінець"
        book.save(update_fields=["title"])
    assert "Кінець" in client.get(detail_url).content.decode()


def test_celery_eager_only_during_tests():
    # Без Redis worker у тестах tasks.delay() працює синхронно; Docker за замовчуванням — ні.
    assert settings.CELERY_TASK_ALWAYS_EAGER is True
    assert set(settings.CELERY_BEAT_SCHEDULE) >= {
        "cancel-stale-orders-every-10-minutes",
        "daily-catalog-csv-report",
        "nightly-session-cleanup",
    }


def test_async_email_task_runs_in_eager_mode(book):
    order = OrderFactory(items=[(book, 1)], email="buyer@example.com")
    result = send_order_created_email_task.delay(order.pk)
    assert result.get() is True
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["buyer@example.com"]


def test_generate_catalog_report_to_csv(tmp_path, settings, book):
    settings.REPORTS_DIR = tmp_path
    result = generate_catalog_report.delay()
    path = Path(result.get())
    assert path.is_file() and path.parent == tmp_path
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0][0:4] == ["ID", "Назва", "Автор", "Категорія"]
    assert any(row[1] == book.title for row in rows[1:])


def test_session_cleanup_invokes_django_command():
    with mock.patch("config.tasks.call_command") as call:
        result = cleanup_expired_sessions.delay()
    assert result.get() == "expired sessions removed"
    call.assert_called_once_with("clearsessions")


def test_periodic_cancel_task_uses_existing_service():
    with mock.patch("orders.services.cancel_stale_orders", return_value=2) as cancel:
        result = cancel_stale_orders_task.delay()
    assert result.get() == 2
    assert cancel.call_args.kwargs["older_than"].total_seconds() == settings.STRIPE_SESSION_TTL + 600


def test_unavailable_broker_does_not_break_confirmed_checkout(db):
    with mock.patch("orders.tasks.send_order_created_email_task.delay", side_effect=ConnectionError("offline")):
        assert queue_order_created_email(12345) is False


def test_async_email_preserves_selected_language(book):
    from django.utils import translation

    order = OrderFactory(items=[(book, 1)], email="buyer@example.com")
    with translation.override("en"):
        assert queue_order_created_email(order.pk) is True
    assert "Order #" in mail.outbox[0].subject
