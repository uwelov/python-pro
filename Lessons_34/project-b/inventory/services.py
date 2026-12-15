"""Business logic of the warehouse. Every mutation is atomic and locks the affected rows.

Reservation lifecycle (driven by ProjectA through the API)::

    reserve  -> ACTIVE --commit--> COMMITTED   (order paid: units leave the warehouse)
                   |--release--> RELEASED      (order cancelled)
                   `--TTL------> EXPIRED      (Celery beat, see tasks.expire_reservations)

All transitions are idempotent so that retried HTTP calls / Celery tasks are safe.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import cache as stock_cache
from .exceptions import (
    EmptyReservationError, InsufficientStockError, InvalidReservationState, ReservationNotFound, UnknownBookError,
)
from .models import Reservation, ReservationLine, StockItem, StockMovement

logger = logging.getLogger(__name__)


def _merge_lines(lines: Iterable[tuple[int, int]]) -> dict[int, int]:
    merged: dict[int, int] = defaultdict(int)
    for book_id, quantity in lines:
        merged[int(book_id)] += int(quantity)
    return dict(merged)


def _lock_items(book_ids: Iterable[int]) -> dict[int, StockItem]:
    """Lock rows ordered by pk to avoid deadlocks between concurrent reservations."""
    items = StockItem.objects.select_for_update().filter(book_id__in=list(book_ids)).order_by("pk")
    return {item.book_id: item for item in items}


def _invalidate_after_commit(book_ids: Iterable[int]) -> None:
    ids = list(book_ids)
    transaction.on_commit(lambda: stock_cache.invalidate(ids))


def _record(item: StockItem, kind: str, *, on_hand: int = 0, reserved: int = 0, reference: str = "", note: str = "", user=None):
    StockMovement.objects.create(
        stock_item=item, kind=kind, delta_on_hand=on_hand, delta_reserved=reserved,
        reference=reference, note=note, created_by=user,
    )


@transaction.atomic
def reserve(*, order_id: int, lines: Iterable[tuple[int, int]], user=None, ttl_minutes: int | None = None) -> tuple[Reservation, bool]:
    """Reserves units for an order. Returns ``(reservation, created)``.

    Idempotent: a second call for the same ``order_id`` returns the existing ACTIVE/COMMITTED
    reservation (``created=False``). RELEASED/EXPIRED reservations are final -> ``InvalidReservationState``.
    """
    wanted = _merge_lines(lines)
    if not wanted:
        raise EmptyReservationError("A reservation needs at least one line.")

    existing = Reservation.objects.select_for_update().filter(order_id=order_id).first()
    if existing is not None:
        if existing.status in (Reservation.Status.ACTIVE, Reservation.Status.COMMITTED):
            return existing, False
        raise InvalidReservationState(f"Reservation for order {order_id} is already {existing.status}.")

    items = _lock_items(wanted)
    missing = set(wanted) - set(items)
    if missing:
        raise UnknownBookError(missing)
    shortages = [
        {"book_id": book_id, "requested": qty, "available": items[book_id].available}
        for book_id, qty in sorted(wanted.items()) if items[book_id].available < qty
    ]
    if shortages:
        logger.warning("Order %s rejected, insufficient stock: %s", order_id, shortages)
        raise InsufficientStockError(shortages)

    ttl = ttl_minutes if ttl_minutes is not None else settings.RESERVATION_TTL_MINUTES
    reservation = Reservation.objects.create(
        order_id=order_id, expires_at=timezone.now() + timedelta(minutes=ttl), created_by=user
    )
    for book_id, qty in sorted(wanted.items()):
        item = items[book_id]
        item.quantity_reserved += qty
        item.save(update_fields=["quantity_reserved", "updated_at"])
        ReservationLine.objects.create(reservation=reservation, stock_item=item, quantity=qty)
        _record(item, StockMovement.Kind.RESERVE, reserved=qty, reference=f"order:{order_id}", user=user)
    _invalidate_after_commit(wanted)
    logger.info("Reserved stock for order %s (%d lines)", order_id, len(wanted))
    return reservation, True


def _get_locked_reservation(order_id: int) -> Reservation:
    try:
        return Reservation.objects.select_for_update().prefetch_related("lines").get(order_id=order_id)
    except Reservation.DoesNotExist:
        raise ReservationNotFound(f"No reservation for order {order_id}.") from None


@transaction.atomic
def commit(order_id: int, *, user=None) -> Reservation:
    """The order is paid: units physically leave the warehouse (on_hand and reserved both decrease)."""
    reservation = _get_locked_reservation(order_id)
    if reservation.status == Reservation.Status.COMMITTED:
        return reservation
    if reservation.status != Reservation.Status.ACTIVE:
        raise InvalidReservationState(f"Cannot commit a {reservation.status} reservation (order {order_id}).")

    lines = list(reservation.lines.all())
    items = _lock_items(line.stock_item.book_id for line in lines)
    for line in lines:
        item = items[line.stock_item.book_id]
        item.quantity_on_hand -= line.quantity
        item.quantity_reserved -= line.quantity
        item.save(update_fields=["quantity_on_hand", "quantity_reserved", "updated_at"])
        _record(item, StockMovement.Kind.COMMIT, on_hand=-line.quantity, reserved=-line.quantity,
                reference=f"order:{order_id}", user=user)
    reservation.status = Reservation.Status.COMMITTED
    reservation.save(update_fields=["status", "updated_at"])
    _invalidate_after_commit(items)
    logger.info("Committed reservation of order %s", order_id)
    return reservation


def _release(reservation: Reservation, final_status: str, *, user=None, note: str = "") -> None:
    lines = list(reservation.lines.all())
    items = _lock_items(line.stock_item.book_id for line in lines)
    for line in lines:
        item = items[line.stock_item.book_id]
        item.quantity_reserved -= line.quantity
        item.save(update_fields=["quantity_reserved", "updated_at"])
        _record(item, StockMovement.Kind.RELEASE, reserved=-line.quantity,
                reference=f"order:{reservation.order_id}", note=note, user=user)
    reservation.status = final_status
    reservation.save(update_fields=["status", "updated_at"])
    _invalidate_after_commit(items)


@transaction.atomic
def release(order_id: int, *, user=None) -> Reservation:
    """The order was cancelled: reserved units become available again."""
    reservation = _get_locked_reservation(order_id)
    if reservation.status in (Reservation.Status.RELEASED, Reservation.Status.EXPIRED):
        return reservation
    if reservation.status == Reservation.Status.COMMITTED:
        raise InvalidReservationState(f"Order {order_id} is already shipped; use a return flow instead.")
    _release(reservation, Reservation.Status.RELEASED, user=user)
    logger.info("Released reservation of order %s", order_id)
    return reservation


def expire_reservations(*, now=None) -> int:
    """Releases ACTIVE reservations whose TTL elapsed. Each one in its own transaction."""
    now = now or timezone.now()
    ids = list(Reservation.objects.filter(status=Reservation.Status.ACTIVE, expires_at__lt=now).values_list("order_id", flat=True))
    expired = 0
    for order_id in ids:
        with transaction.atomic():
            reservation = _get_locked_reservation(order_id)
            if reservation.status != Reservation.Status.ACTIVE:  # changed concurrently
                continue
            _release(reservation, Reservation.Status.EXPIRED, note="TTL expired")
            expired += 1
    if expired:
        logger.warning("Expired %d stale reservations", expired)
    return expired


@transaction.atomic
def receive_stock(item: StockItem, quantity: int, *, user=None, note: str = "") -> StockItem:
    """Books arrive at the warehouse (delivery from a supplier)."""
    if quantity < 1:
        raise ValueError("Quantity must be positive.")
    item = StockItem.objects.select_for_update().get(pk=item.pk)
    item.quantity_on_hand += quantity
    item.save(update_fields=["quantity_on_hand", "updated_at"])
    _record(item, StockMovement.Kind.RECEIPT, on_hand=quantity, note=note, user=user)
    _invalidate_after_commit([item.book_id])
    return item


@transaction.atomic
def adjust_stock(item: StockItem, new_on_hand: int, *, user=None, note: str = "") -> StockItem:
    """Inventory count correction. Cannot go below what is already reserved."""
    item = StockItem.objects.select_for_update().get(pk=item.pk)
    if new_on_hand < item.quantity_reserved:
        raise InsufficientStockError([{"book_id": item.book_id, "requested": item.quantity_reserved, "available": new_on_hand}])
    delta = new_on_hand - item.quantity_on_hand
    item.quantity_on_hand = new_on_hand
    item.save(update_fields=["quantity_on_hand", "updated_at"])
    _record(item, StockMovement.Kind.ADJUSTMENT, on_hand=delta, note=note, user=user)
    _invalidate_after_commit([item.book_id])
    return item


def availability_for(book_ids: Iterable[int]) -> dict[int, dict]:
    """Cached availability lookup. Unknown books are simply absent from the result."""
    ids = list(dict.fromkeys(int(i) for i in book_ids))
    result = stock_cache.get_availability_many(ids)
    missing = [i for i in ids if i not in result]
    if missing:
        fresh = {
            item.book_id: {
                "book_id": item.book_id, "on_hand": item.quantity_on_hand,
                "reserved": item.quantity_reserved, "available": item.available,
            }
            for item in StockItem.objects.filter(book_id__in=missing)
        }
        stock_cache.set_availability_many(fresh)
        result.update(fresh)
    return result
