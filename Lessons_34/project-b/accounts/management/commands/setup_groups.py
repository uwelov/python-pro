"""Creates the permission groups (idempotent)."""

from __future__ import annotations

from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

from accounts.permissions_config import GROUPS_PERMISSIONS


class Command(BaseCommand):
    help = "Create groups Warehouse Managers / Warehouse Operators / Service Clients with their permissions."

    def handle(self, *args, **options):
        for group_name, models in GROUPS_PERMISSIONS.items():
            group, created = Group.objects.get_or_create(name=group_name)
            codenames = [c for names in models.values() for c in names]
            perms = Permission.objects.filter(content_type__app_label="inventory", codename__in=codenames)
            group.permissions.set(perms)
            self.stdout.write(
                self.style.SUCCESS(f"Group '{group_name}' {'created' if created else 'updated'}: {perms.count()} permissions")
            )
