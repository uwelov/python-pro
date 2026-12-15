"""Creates (or updates) the machine account that ProjectA uses to call this API."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from accounts.permissions_config import SERVICES


class Command(BaseCommand):
    help = "create_service_account <username> <password> - user in group 'Service Clients' (JWT machine client)."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("password")

    def handle(self, *args, username, password, **options):
        if len(password) < 12:
            raise CommandError("Service account password must be at least 12 characters.")
        call_command("setup_groups", verbosity=0)
        user, created = get_user_model().objects.get_or_create(username=username, defaults={"is_service_account": True})
        user.is_service_account = True
        user.set_password(password)
        user.save()
        user.groups.set([Group.objects.get(name=SERVICES)])
        self.stdout.write(self.style.SUCCESS(f"Service account '{username}' {'created' if created else 'updated'}."))
