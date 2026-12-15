"""Custom user model of the warehouse service (must exist before the first migration)."""

from __future__ import annotations

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils.translation import gettext_lazy as _


class User(AbstractUser):
    """Warehouse staff member or a service account (e.g. the ProjectA integration user)."""

    phone_number = models.CharField(_("Phone"), max_length=32, blank=True)
    is_service_account = models.BooleanField(
        _("Service account"),
        default=False,
        help_text=_("Machine-to-machine account used by another service via JWT."),
    )

    class Meta:
        verbose_name = _("User")
        verbose_name_plural = _("Users")

    def __str__(self) -> str:
        return self.get_username()
