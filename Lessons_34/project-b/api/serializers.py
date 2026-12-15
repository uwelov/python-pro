from __future__ import annotations

from django.conf import settings
from rest_framework import serializers

from inventory.models import Reservation, ReservationLine, StockItem


class StockItemSerializer(serializers.ModelSerializer):
    available = serializers.IntegerField(read_only=True)
    is_low = serializers.BooleanField(read_only=True)
    initial_quantity = serializers.IntegerField(write_only=True, required=False, min_value=0, default=0)

    class Meta:
        model = StockItem
        fields = [
            "id", "book_id", "title", "location", "quantity_on_hand", "quantity_reserved", "available",
            "reorder_level", "is_low", "initial_quantity", "updated_at",
        ]
        # Quantities change only through reserve / commit / release / receive (audit log).
        read_only_fields = ["quantity_on_hand", "quantity_reserved", "updated_at"]

    def create(self, validated_data):
        from inventory import services

        initial = validated_data.pop("initial_quantity", 0)
        item = super().create(validated_data)
        if initial:
            item = services.receive_stock(item, initial, user=self.context["request"].user, note="initial stock")
        return item

    def update(self, instance, validated_data):
        validated_data.pop("initial_quantity", None)
        return super().update(instance, validated_data)


class ReceiveSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1, max_value=100_000)
    note = serializers.CharField(required=False, allow_blank=True, max_length=255, default="")


class AvailabilitySerializer(serializers.Serializer):
    book_id = serializers.IntegerField()
    on_hand = serializers.IntegerField()
    reserved = serializers.IntegerField()
    available = serializers.IntegerField()


class ReservationLineInSerializer(serializers.Serializer):
    book_id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, max_value=10_000)


class ReservationCreateSerializer(serializers.Serializer):
    order_id = serializers.IntegerField(min_value=1, help_text="Order id in ProjectA (idempotency key)")
    ttl_minutes = serializers.IntegerField(required=False, min_value=1, max_value=7 * 24 * 60)
    lines = ReservationLineInSerializer(many=True, allow_empty=False, max_length=100)

    def validate_lines(self, lines):
        return lines

    def validate(self, attrs):
        attrs.setdefault("ttl_minutes", settings.RESERVATION_TTL_MINUTES)
        return attrs


class ReservationLineSerializer(serializers.ModelSerializer):
    book_id = serializers.IntegerField(source="stock_item.book_id", read_only=True)

    class Meta:
        model = ReservationLine
        fields = ["book_id", "quantity"]


class ReservationSerializer(serializers.ModelSerializer):
    lines = ReservationLineSerializer(many=True, read_only=True)

    class Meta:
        model = Reservation
        fields = ["order_id", "status", "expires_at", "lines", "created_at", "updated_at"]


class LowStockRowSerializer(serializers.Serializer):
    book_id = serializers.IntegerField()
    title = serializers.CharField()
    available = serializers.IntegerField()
    reorder_level = serializers.IntegerField()


class AnalyticsSerializer(serializers.Serializer):
    generated_at = serializers.DateTimeField()
    items = serializers.IntegerField()
    units_on_hand = serializers.IntegerField()
    units_reserved = serializers.IntegerField()
    units_available = serializers.IntegerField()
    low_stock = LowStockRowSerializer(many=True)
    reservations = serializers.DictField(child=serializers.IntegerField())
    movements_last_7_days = serializers.DictField(child=serializers.IntegerField())
