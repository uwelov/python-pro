"""REST API of the warehouse (ViewSets + a small APIView for analytics)."""

from __future__ import annotations

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenBlacklistView, TokenObtainPairView, TokenRefreshView, TokenVerifyView

from inventory import analytics, services
from inventory.models import Reservation, StockItem

from .permissions import has_perm
from .serializers import (
    AnalyticsSerializer, AvailabilitySerializer, ReceiveSerializer, ReservationCreateSerializer,
    ReservationSerializer, StockItemSerializer,
)

MAX_BULK_IDS = 100


# ------------------------------------------------------------------- JWT
@extend_schema(tags=["auth"], summary="Obtain a JWT pair")
class TokenObtainView(TokenObtainPairView):
    """``POST {username, password}`` -> ``{access, refresh}``."""


@extend_schema(tags=["auth"], summary="Refresh the access token")
class TokenRefreshView_(TokenRefreshView):
    """Rotates the refresh token."""


@extend_schema(tags=["auth"], summary="Verify a token")
class TokenVerifyView_(TokenVerifyView):
    """200 if the token is valid."""


@extend_schema(tags=["auth"], summary="Blacklist a refresh token (logout)")
class TokenBlacklistView_(TokenBlacklistView):
    """Revokes the refresh token."""


class PerActionPermissionMixin:
    """Class-based building block: ``required_perms = {"list": "app.perm", ...}`` per action (+ ``default``)."""

    required_perms: dict[str, str] = {}

    def get_permissions(self):
        codename = self.required_perms.get(self.action) or self.required_perms.get("default")
        classes = [IsAuthenticated] + ([has_perm(codename)] if codename else [])
        return [cls() for cls in classes]


# ----------------------------------------------------------------- Stock
@extend_schema_view(
    list=extend_schema(tags=["stock"], summary="List stock items"),
    retrieve=extend_schema(tags=["stock"], summary="Stock item"),
    create=extend_schema(tags=["stock"], summary="Register a book in the warehouse"),
    update=extend_schema(tags=["stock"], summary="Replace item metadata (quantities are read-only)"),
    partial_update=extend_schema(tags=["stock"], summary="Change item metadata"),
    destroy=extend_schema(tags=["stock"], summary="Delete an item (blocked while it has reservation lines)"),
)
class StockItemViewSet(PerActionPermissionMixin, viewsets.ModelViewSet):
    """Physical stock. Read: ``view_stockitem``; write: manager group; receive: ``receive_stock``."""

    queryset = StockItem.objects.all()
    serializer_class = StockItemSerializer
    filterset_fields = {"book_id": ["exact"], "location": ["exact"]}
    search_fields = ["title", "location"]
    ordering_fields = ["book_id", "title", "quantity_on_hand", "updated_at"]
    required_perms = {
        "default": "inventory.view_stockitem",
        "create": "inventory.add_stockitem",
        "update": "inventory.change_stockitem",
        "partial_update": "inventory.change_stockitem",
        "destroy": "inventory.delete_stockitem",
        "receive": "inventory.receive_stock",
    }

    @extend_schema(tags=["stock"], summary="Receive a delivery", request=ReceiveSerializer, responses=StockItemSerializer)
    @action(detail=True, methods=["post"])
    def receive(self, request, pk=None):
        """Adds units to ``quantity_on_hand`` and writes a movement."""
        serializer = ReceiveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = services.receive_stock(self.get_object(), serializer.validated_data["quantity"],
                                      user=request.user, note=serializer.validated_data["note"])
        return Response(StockItemSerializer(item).data)

    @extend_schema(
        tags=["stock"], summary="Bulk availability (cached)",
        parameters=[OpenApiParameter("book_ids", OpenApiTypes.STR, description="Comma-separated ProjectA book ids, max 100")],
        responses=AvailabilitySerializer(many=True),
    )
    @action(detail=False, methods=["get"], pagination_class=None)
    def availability(self, request):
        """Availability for many books in one call; used by ProjectA's catalog."""
        raw = request.query_params.get("book_ids", "")
        try:
            ids = [int(part) for part in raw.split(",") if part.strip()]
        except ValueError:
            raise ValidationError({"book_ids": "Must be a comma-separated list of integers."}) from None
        if not ids:
            raise ValidationError({"book_ids": "This query parameter is required."})
        if len(ids) > MAX_BULK_IDS:
            raise ValidationError({"book_ids": f"At most {MAX_BULK_IDS} ids per request."})
        data = services.availability_for(ids)
        return Response([data[i] for i in dict.fromkeys(ids) if i in data])


# ---------------------------------------------------------- Reservations
@extend_schema_view(
    list=extend_schema(tags=["reservations"], summary="List reservations"),
    retrieve=extend_schema(tags=["reservations"], summary="Reservation by ProjectA order id"),
)
class ReservationViewSet(PerActionPermissionMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Reservation lifecycle for ProjectA orders: reserve -> commit | release (TTL expiry in background)."""

    serializer_class = ReservationSerializer
    lookup_field = "order_id"
    filterset_fields = ["status", "order_id"]
    ordering_fields = ["created_at", "expires_at"]
    required_perms = {
        "default": "inventory.view_reservation",
        "create": "inventory.manage_reservations",
        "commit": "inventory.manage_reservations",
        "release": "inventory.manage_reservations",
    }

    def get_queryset(self):
        return Reservation.objects.prefetch_related("lines__stock_item")

    @extend_schema(
        tags=["reservations"], summary="Reserve stock for an order (idempotent by order_id)",
        request=ReservationCreateSerializer, responses={201: ReservationSerializer, 200: ReservationSerializer},
    )
    def create(self, request):
        """201 when created, 200 when the order already has an active/committed reservation.

        409 `insufficient_stock` (with per-book shortages), 422 `unknown_book`.
        """
        serializer = ReservationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        reservation, created = services.reserve(
            order_id=data["order_id"], lines=[(row["book_id"], row["quantity"]) for row in data["lines"]],
            user=request.user, ttl_minutes=data["ttl_minutes"],
        )
        reservation = self.get_queryset().get(pk=reservation.pk)
        return Response(ReservationSerializer(reservation).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @extend_schema(tags=["reservations"], summary="Commit (order paid, units shipped)", request=None, responses=ReservationSerializer)
    @action(detail=True, methods=["post"])
    def commit(self, request, order_id=None):
        reservation = services.commit(int(order_id), user=request.user)
        return Response(ReservationSerializer(self.get_queryset().get(pk=reservation.pk)).data)

    @extend_schema(tags=["reservations"], summary="Release (order cancelled)", request=None, responses=ReservationSerializer)
    @action(detail=True, methods=["post"])
    def release(self, request, order_id=None):
        reservation = services.release(int(order_id), user=request.user)
        return Response(ReservationSerializer(self.get_queryset().get(pk=reservation.pk)).data)


# -------------------------------------------------------------- Analytics
class AnalyticsSummaryView(APIView):
    """Cached summary: totals, low-stock list, reservations by status, 7-day movements."""

    def get_permissions(self):
        return [IsAuthenticated(), has_perm("inventory.view_stockitem")()]

    @extend_schema(tags=["analytics"], summary="Warehouse summary", responses=AnalyticsSerializer)
    def get(self, request):
        return Response(analytics.get_summary())
