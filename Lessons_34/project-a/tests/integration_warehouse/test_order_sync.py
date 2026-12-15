"""Замовлення A <-> резервації B: хуки в сервісах + Celery-задача (CELERY_TASK_ALWAYS_EAGER у тестах)."""

from datetime import timedelta
from unittest import mock

import pytest
import requests
from django.utils import timezone

from orders import services, tasks
from orders.models import Order

from tests.factories import BookFactory, OrderFactory, UserFactory

from .conftest import WAREHOUSE

pytestmark = pytest.mark.django_db
RES = f"{WAREHOUSE}/api/v1/reservations/"


def make_order(django_capture_on_commit_callbacks, **kw):
    book = BookFactory(stock=10)
    with django_capture_on_commit_callbacks(execute=True):
        order = services.create_order(user=UserFactory(), full_name="A", email="a@example.com", lines=[(book.pk, 2)], notify=False, **kw)
    order.refresh_from_db()
    return order, book


def test_create_order_reserves_on_warehouse(mock_warehouse, django_capture_on_commit_callbacks):
    mock_warehouse.post(RES, json={"status": "active"}, status=201)
    order, book = make_order(django_capture_on_commit_callbacks)
    assert order.warehouse_status == Order.WarehouseStatus.RESERVED and order.warehouse_error == ""
    assert mock_warehouse.calls[-1].request.body == (
        f'{{"order_id": {order.pk}, "lines": [{{"book_id": {book.pk}, "quantity": 2}}]}}'.encode())


def test_payment_commits_reservation(mock_warehouse, django_capture_on_commit_callbacks):
    mock_warehouse.post(RES, json={}, status=201)
    mock_warehouse.post(f"{RES}1/commit/", json={})
    order, _ = make_order(django_capture_on_commit_callbacks)
    mock_warehouse.post(f"{RES}{order.pk}/commit/", json={"status": "committed"})
    with django_capture_on_commit_callbacks(execute=True):
        assert services.mark_order_paid(order.pk)
    order.refresh_from_db()
    assert order.warehouse_status == Order.WarehouseStatus.COMMITTED
    assert any(c.request.url.endswith(f"{order.pk}/commit/") for c in mock_warehouse.calls)


def test_cancel_releases_reservation(mock_warehouse, django_capture_on_commit_callbacks):
    mock_warehouse.post(RES, json={}, status=201)
    order, _ = make_order(django_capture_on_commit_callbacks)
    mock_warehouse.post(f"{RES}{order.pk}/release/", json={"status": "released"})
    with django_capture_on_commit_callbacks(execute=True):
        assert services.cancel_order(order.pk)
    order.refresh_from_db()
    assert order.warehouse_status == Order.WarehouseStatus.RELEASED


def test_cancel_when_nothing_was_reserved_is_fine(mock_warehouse, django_capture_on_commit_callbacks):
    mock_warehouse.post(RES, json={"code": "insufficient_stock", "detail": "no"}, status=409)
    order, _ = make_order(django_capture_on_commit_callbacks)
    assert order.warehouse_status == Order.WarehouseStatus.FAILED
    mock_warehouse.post(f"{RES}{order.pk}/release/", status=404, json={"code": "reservation_not_found"})
    with django_capture_on_commit_callbacks(execute=True):
        services.cancel_order(order.pk)
    order.refresh_from_db()
    assert order.warehouse_status == Order.WarehouseStatus.RELEASED


def test_paid_event_is_self_sufficient_even_if_reserve_was_never_sent(mock_warehouse, django_capture_on_commit_callbacks):
    """Порядок подій не важливий: «оплачено» саме зарезервує й підтвердить."""
    order = OrderFactory(warehouse_status=Order.WarehouseStatus.PENDING, status=Order.Status.PAID)
    book = BookFactory()
    order.items.create(book=book, book_title=book.title, price=book.price, quantity=1)
    mock_warehouse.post(RES, json={}, status=200)
    mock_warehouse.post(f"{RES}{order.pk}/commit/", json={})
    assert tasks.sync_order_with_warehouse_task(order.pk) == "committed"


def test_rejection_marks_failed_without_retry_and_logs_error(mock_warehouse, django_capture_on_commit_callbacks, caplog):
    mock_warehouse.post(RES, json={"code": "insufficient_stock", "detail": "Insufficient stock"}, status=409)
    with caplog.at_level("ERROR", logger="orders.tasks"):
        order, _ = make_order(django_capture_on_commit_callbacks)
    assert order.warehouse_status == Order.WarehouseStatus.FAILED
    assert "insufficient_stock" in order.warehouse_error
    assert "Склад відмовив" in caplog.text
    assert len([c for c in mock_warehouse.calls if c.request.url == RES]) == 1  # без повторів
    assert order.status == Order.Status.PENDING  # замовлення клієнта НЕ ламається через склад


def test_transient_errors_retry_then_succeed(mock_warehouse, eager_retries, django_capture_on_commit_callbacks):
    mock_warehouse.post(RES, status=503, json={})
    mock_warehouse.post(RES, json={}, status=201)
    order, _ = make_order(django_capture_on_commit_callbacks)
    assert order.warehouse_status == Order.WarehouseStatus.RESERVED
    assert len([c for c in mock_warehouse.calls if c.request.url == RES]) == 2


def test_gives_up_after_max_retries_and_marks_failed(mock_warehouse, eager_retries, django_capture_on_commit_callbacks, caplog):
    mock_warehouse.post(RES, body=requests.ConnectionError("down"))
    with caplog.at_level("ERROR", logger="orders.tasks"):
        order, _ = make_order(django_capture_on_commit_callbacks)
    assert order.warehouse_status == Order.WarehouseStatus.FAILED and order.warehouse_error.startswith("unavailable")
    assert len([c for c in mock_warehouse.calls if c.request.url == RES]) == 3  # 1 + WAREHOUSE_SYNC_MAX_RETRIES(2)
    assert "не синхронізовано" in caplog.text
    assert order.status == Order.Status.PENDING


def test_warehouse_disabled_changes_nothing(settings, django_capture_on_commit_callbacks):
    settings.WAREHOUSE_ENABLED = False  # жодного мок-сервера: будь-який HTTP-виклик впав би
    order, book = make_order(django_capture_on_commit_callbacks)
    assert order.warehouse_status == Order.WarehouseStatus.DISABLED
    book.refresh_from_db()
    assert book.stock == 8


def test_legacy_orders_are_left_alone(mock_warehouse, django_capture_on_commit_callbacks):
    legacy = OrderFactory()  # створене до підключення складу -> disabled
    with django_capture_on_commit_callbacks(execute=True):
        services.mark_order_paid(legacy.pk)
    legacy.refresh_from_db()
    assert legacy.warehouse_status == Order.WarehouseStatus.DISABLED
    assert not [c for c in mock_warehouse.calls if "/reservations/" in c.request.url]


def test_task_skips_missing_and_disabled_orders(mock_warehouse):
    assert tasks.sync_order_with_warehouse_task(999999) == "skipped"
    assert tasks.sync_order_with_warehouse_task(OrderFactory().pk) == "skipped"


def test_order_without_live_books_has_nothing_to_reserve(mock_warehouse):
    order = OrderFactory(warehouse_status=Order.WarehouseStatus.PENDING)
    order.items.create(book=None, book_title="Deleted", price=1, quantity=1)
    assert tasks.sync_order_with_warehouse_task(order.pk) == "disabled"


def test_redis_outage_does_not_break_checkout(mock_warehouse, django_capture_on_commit_callbacks, caplog):
    with mock.patch.object(tasks.sync_order_with_warehouse_task, "delay", side_effect=ConnectionError("redis down")):
        with caplog.at_level("ERROR", logger="orders.tasks"):
            order, _ = make_order(django_capture_on_commit_callbacks)
    assert order.warehouse_status == Order.WarehouseStatus.PENDING  # залишається pending -> reconcile підхопить
    assert "Не вдалося поставити синхронізацію" in caplog.text


def test_reconcile_requeues_stale_pending_orders(mock_warehouse):
    stale = OrderFactory(warehouse_status=Order.WarehouseStatus.PENDING)
    fresh = OrderFactory(warehouse_status=Order.WarehouseStatus.PENDING)
    Order.objects.filter(pk=stale.pk).update(updated_at=timezone.now() - timedelta(minutes=30))
    with mock.patch.object(tasks, "queue_warehouse_sync") as queue:
        assert tasks.reconcile_warehouse_task() == 1
    queue.assert_called_once_with(stale.pk)
    assert fresh.pk != stale.pk


def test_reconcile_retries_transient_failures_but_not_business_rejections(mock_warehouse):
    long_ago = timezone.now() - timedelta(hours=1)
    down = OrderFactory(warehouse_status=Order.WarehouseStatus.FAILED, warehouse_error="unavailable: boom")
    rejected = OrderFactory(warehouse_status=Order.WarehouseStatus.FAILED, warehouse_error="insufficient_stock: no")
    recent = OrderFactory(warehouse_status=Order.WarehouseStatus.FAILED, warehouse_error="unavailable: boom")
    Order.objects.filter(pk__in=[down.pk, rejected.pk]).update(updated_at=long_ago)
    with mock.patch.object(tasks, "queue_warehouse_sync") as queue:
        assert tasks.reconcile_warehouse_task() == 1
    queue.assert_called_once_with(down.pk)
    assert rejected.pk != recent.pk
