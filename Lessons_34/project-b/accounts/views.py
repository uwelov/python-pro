"""Login / logout (class-based views extending Django's built-ins)."""

from django.contrib.auth.views import LoginView, LogoutView


class WarehouseLoginView(LoginView):
    """Bootstrap login page for warehouse staff."""

    template_name = "accounts/login.html"
    redirect_authenticated_user = True


class WarehouseLogoutView(LogoutView):
    """POST-only logout (Django >= 5)."""
