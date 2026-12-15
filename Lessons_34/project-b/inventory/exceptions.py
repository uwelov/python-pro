"""Domain errors raised by ``inventory.services`` (the API maps them to HTTP codes)."""

from __future__ import annotations


class WarehouseError(Exception):
    """Base class."""


class UnknownBookError(WarehouseError):
    """A book id is not registered in the warehouse."""

    def __init__(self, book_ids):
        self.book_ids = sorted(book_ids)
        super().__init__(f"Unknown book ids: {self.book_ids}")


class InsufficientStockError(WarehouseError):
    """Not enough available units. ``shortages`` = [{book_id, requested, available}]."""

    def __init__(self, shortages):
        self.shortages = shortages
        super().__init__("Insufficient stock: " + ", ".join(
            f"book {s['book_id']}: requested {s['requested']}, available {s['available']}" for s in shortages))


class InvalidReservationState(WarehouseError):
    """The requested transition is not allowed from the current status."""


class EmptyReservationError(WarehouseError):
    """No lines in the request."""


class ReservationNotFound(WarehouseError):
    """No reservation for this order id."""
