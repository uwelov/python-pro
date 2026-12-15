"""Warehouse domain: stock items, reservations for ProjectA orders, audit log of movements."""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.urls import reverse
from django.utils.translation import gettext_lazy as _


class StockItem(models.Model):
    """Physical stock of one book. ``book_id`` is the primary key of the Book in ProjectA."""

    book_id = models.PositiveIntegerField(_("Book ID (ProjectA)"), unique=True)
    title = models.CharField(_("Title"), max_length=255, blank=True)
    location = models.CharField(_("Shelf / location"), max_length=64, blank=True)
    quantity_on_hand = models.PositiveIntegerField(_("On hand"), default=0)
    quantity_reserved = models.PositiveIntegerField(_("Reserved"), default=0)
    reorder_level = models.PositiveIntegerField(_("Reorder level"), default=5)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Stock item")
        verbose_name_plural = _("Stock items")
        ordering = ["title", "book_id"]
        permissions = [("receive_stock", "Can receive stock into the warehouse")]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity_reserved__lte=F("quantity_on_hand")), name="stock_reserved_lte_on_hand"
            ),
        ]

    def __str__(self) -> str:
        return f"#{self.book_id} {self.title}".strip()

    def get_absolute_url(self) -> str:
        return reverse("inventory:stock-detail", kwargs={"pk": self.pk})

    @property
    def available(self) -> int:
        """Units that can still be reserved."""
        return self.quantity_on_hand - self.quantity_reserved

    @property
    def is_low(self) -> bool:
        return self.available <= self.reorder_level


class Reservation(models.Model):
    """Units held for one order of ProjectA. ``order_id`` makes the API idempotent."""

    class Status(models.TextChoices):
        ACTIVE = "active", _("Active")
        COMMITTED = "committed", _("Committed (shipped)")
        RELEASED = "released", _("Released")
        EXPIRED = "expired", _("Expired")

    order_id = models.PositiveIntegerField(_("Order ID (ProjectA)"), unique=True)
    status = models.CharField(_("Status"), max_length=12, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    expires_at = models.DateTimeField(_("Expires at"))
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="reservations"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Reservation")
        verbose_name_plural = _("Reservations")
        ordering = ["-created_at"]
        permissions = [("manage_reservations", "Can reserve / commit / release stock for orders")]
        indexes = [models.Index(fields=["status", "expires_at"])]

    def __str__(self) -> str:
        return f"Reservation for order #{self.order_id} ({self.status})"

    @property
    def is_active(self) -> bool:
        return self.status == self.Status.ACTIVE


class ReservationLine(models.Model):
    reservation = models.ForeignKey(Reservation, related_name="lines", on_delete=models.CASCADE)
    stock_item = models.ForeignKey(StockItem, related_name="reservation_lines", on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gte=1), name="reservationline_quantity_gte_1"),
            models.UniqueConstraint(fields=["reservation", "stock_item"], name="unique_line_per_item"),
        ]

    def __str__(self) -> str:
        return f"{self.stock_item_id} x {self.quantity}"


class StockMovement(models.Model):
    """Append-only audit log: every change of on_hand / reserved is recorded here."""

    class Kind(models.TextChoices):
        RECEIPT = "receipt", _("Receipt")
        RESERVE = "reserve", _("Reserve")
        RELEASE = "release", _("Release")
        COMMIT = "commit", _("Commit (ship)")
        ADJUSTMENT = "adjustment", _("Adjustment")

    stock_item = models.ForeignKey(StockItem, related_name="movements", on_delete=models.CASCADE)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    delta_on_hand = models.IntegerField(default=0)
    delta_reserved = models.IntegerField(default=0)
    reference = models.CharField(max_length=64, blank=True, help_text="e.g. order:123")
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("Stock movement")
        verbose_name_plural = _("Stock movements")
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["stock_item", "-created_at"])]

    def __str__(self) -> str:
        return f"{self.kind} {self.delta_on_hand:+d}/{self.delta_reserved:+d}"
