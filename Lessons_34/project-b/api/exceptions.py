"""One error format for the whole API: ``{"detail": "...", "code": "..."}`` (+ extra context)."""

from __future__ import annotations

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from inventory import exceptions as domain


def api_exception_handler(exc, context):
    """Maps domain errors of ``inventory.services`` to HTTP responses, then falls back to DRF."""
    if isinstance(exc, domain.InsufficientStockError):
        return Response({"detail": str(exc), "code": "insufficient_stock", "shortages": exc.shortages}, status=status.HTTP_409_CONFLICT)
    if isinstance(exc, domain.UnknownBookError):
        return Response({"detail": str(exc), "code": "unknown_book", "book_ids": exc.book_ids}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
    if isinstance(exc, domain.InvalidReservationState):
        return Response({"detail": str(exc), "code": "invalid_state"}, status=status.HTTP_409_CONFLICT)
    if isinstance(exc, domain.ReservationNotFound):
        return Response({"detail": str(exc), "code": "reservation_not_found"}, status=status.HTTP_404_NOT_FOUND)
    if isinstance(exc, domain.EmptyReservationError):
        return Response({"detail": str(exc), "code": "empty_reservation"}, status=status.HTTP_400_BAD_REQUEST)
    return exception_handler(exc, context)
