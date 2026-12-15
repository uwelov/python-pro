from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.utils.translation import gettext_lazy as _

from .models import User


@admin.register(User)
class WarehouseUserAdmin(UserAdmin):
    list_display = ("username", "email", "is_service_account", "is_staff", "is_active")
    list_filter = UserAdmin.list_filter + ("is_service_account",)
    fieldsets = UserAdmin.fieldsets + ((_("Warehouse"), {"fields": ("phone_number", "is_service_account")}),)
