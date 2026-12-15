from datetime import timedelta

import pytest
from django.utils import timezone

from inventory import services
from inventory.exceptions import (
    EmptyReservationError, InsufficientStockError, InvalidReservationState, ReservationNotFound, UnknownBookError,
)
from inventory.models import Reservation, StockMovement

pytestmark = pytest.mark.django_db


def refresh(item):
    item.refresh_from_db()
    return item


def test_reserve_holds_units_and_logs_movements(item, item2):
    reservation, created = services.reserve(order_id=100, lines=[(1, 4), (2, 1)])
    assert created and reservation.status == Reservation.Status.ACTIVE
    assert (refresh(item).quantity_reserved, refresh(item2).quantity_reserved) == (4, 1)
    assert StockMovement.objects.filter(kind="reserve").count() == 2
    assert reservation.expires_at > timezone.now()


def test_reserve_merges_duplicate_lines(item):
    reservation, _ = services.reserve(order_id=1, lines=[(1, 2), (1, 3)])
    assert reservation.lines.get().quantity == 5


def test_reserve_is_idempotent(item):
    first, created1 = services.reserve(order_id=5, lines=[(1, 2)])
    second, created2 = services.reserve(order_id=5, lines=[(1, 2)])
    assert (created1, created2) == (True, False) and first.pk == second.pk
    assert refresh(item).quantity_reserved == 2  # not reserved twice


def test_reserve_insufficient_stock_is_atomic(item, item2):
    with pytest.raises(InsufficientStockError) as exc:
        services.reserve(order_id=9, lines=[(1, 2), (2, 99)])
    assert exc.value.shortages == [{"book_id": 2, "requested": 99, "available": 3}]
    assert refresh(item).quantity_reserved == 0  # nothing partially reserved
    assert not Reservation.objects.filter(order_id=9).exists()


def test_reserve_unknown_book(item):
    with pytest.raises(UnknownBookError) as exc:
        services.reserve(order_id=1, lines=[(1, 1), (404, 1)])
    assert exc.value.book_ids == [404]


def test_reserve_requires_lines():
    with pytest.raises(EmptyReservationError):
        services.reserve(order_id=1, lines=[])


def test_reserve_again_after_release_is_rejected(item):
    services.reserve(order_id=1, lines=[(1, 1)])
    services.release(1)
    with pytest.raises(InvalidReservationState):
        services.reserve(order_id=1, lines=[(1, 1)])


def test_commit_moves_units_out_of_warehouse(item):
    services.reserve(order_id=1, lines=[(1, 4)])
    reservation = services.commit(1)
    item = refresh(item)
    assert reservation.status == Reservation.Status.COMMITTED
    assert (item.quantity_on_hand, item.quantity_reserved) == (6, 0)


def test_commit_is_idempotent_and_final(item):
    services.reserve(order_id=1, lines=[(1, 4)])
    services.commit(1)
    services.commit(1)
    assert refresh(item).quantity_on_hand == 6
    with pytest.raises(InvalidReservationState):
        services.release(1)


def test_release_returns_units_and_is_idempotent(item):
    services.reserve(order_id=1, lines=[(1, 4)])
    services.release(1)
    services.release(1)
    item = refresh(item)
    assert (item.quantity_on_hand, item.quantity_reserved) == (10, 0)
    with pytest.raises(InvalidReservationState):
        services.commit(1)


def test_unknown_reservation():
    with pytest.raises(ReservationNotFound):
        services.commit(12345)
    with pytest.raises(ReservationNotFound):
        services.release(12345)


def test_expire_reservations(item):
    services.reserve(order_id=1, lines=[(1, 2)], ttl_minutes=1)
    services.reserve(order_id=2, lines=[(1, 3)], ttl_minutes=60)
    assert services.expire_reservations(now=timezone.now() + timedelta(minutes=5)) == 1
    assert Reservation.objects.get(order_id=1).status == Reservation.Status.EXPIRED
    assert Reservation.objects.get(order_id=2).status == Reservation.Status.ACTIVE
    assert refresh(item).quantity_reserved == 3
    assert services.expire_reservations(now=timezone.now() + timedelta(minutes=5)) == 0


def test_receive_stock(item, manager):
    services.receive_stock(item, 5, user=manager, note="delivery")
    assert refresh(item).quantity_on_hand == 15
    movement = StockMovement.objects.get(kind="receipt")
    assert (movement.delta_on_hand, movement.created_by, movement.note) == (5, manager, "delivery")
    with pytest.raises(ValueError):
        services.receive_stock(item, 0)


def test_adjust_stock(item):
    services.reserve(order_id=1, lines=[(1, 4)])
    services.adjust_stock(item, 8, note="count")
    assert refresh(item).quantity_on_hand == 8
    with pytest.raises(InsufficientStockError):
        services.adjust_stock(item, 3)  # below reserved


def test_availability_is_cached_and_invalidated(item, django_assert_num_queries):
    assert services.availability_for([1])[1]["available"] == 10
    with django_assert_num_queries(0):  # second call served from cache
        assert services.availability_for([1])[1]["available"] == 10
    services.receive_stock(item, 5)  # invalidates (on_commit runs eagerly outside atomic tests? see below)
    from django.db import transaction  # noqa: F401

    assert services.availability_for([1, 999]).keys() == {1}


def test_cache_invalidation_runs_on_commit(item, django_capture_on_commit_callbacks):
    services.availability_for([1])
    with django_capture_on_commit_callbacks(execute=True):
        services.receive_stock(item, 5)
    assert services.availability_for([1])[1]["available"] == 15
