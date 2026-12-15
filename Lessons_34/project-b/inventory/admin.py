from django.contrib import admin

from .models import Reservation, ReservationLine, StockItem, StockMovement


@admin.register(StockItem)
class StockItemAdmin(admin.ModelAdmin):
    list_display = ("book_id", "title", "quantity_on_hand", "quantity_reserved", "reorder_level", "location")
    search_fields = ("title", "book_id")
    # quantities change only through services (they write the audit log)
    readonly_fields = ("quantity_on_hand", "quantity_reserved")


class ReservationLineInline(admin.TabularInline):
    model = ReservationLine
    extra = 0
    readonly_fields = ("stock_item", "quantity")
    can_delete = False


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ("order_id", "status", "expires_at", "created_at")
    list_filter = ("status",)
    inlines = [ReservationLineInline]
    readonly_fields = ("order_id", "status", "expires_at", "created_by")


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("created_at", "stock_item", "kind", "delta_on_hand", "delta_reserved", "reference")
    list_filter = ("kind",)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
