"""Permission helpers built on Django model permissions (assigned through groups)."""

from __future__ import annotations

from rest_framework.permissions import BasePermission


def has_perm(codename: str) -> type[BasePermission]:
    """Factory: ``has_perm("inventory.view_stockitem")`` -> permission class."""

    class _HasPerm(BasePermission):
        def has_permission(self, request, view) -> bool:
            user = request.user
            return bool(user and user.is_authenticated and user.has_perm(codename))

    _HasPerm.__name__ = f"HasPerm[{codename}]"
    return _HasPerm
