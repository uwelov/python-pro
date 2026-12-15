import json
import logging

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
from django.utils import translation

pytestmark = pytest.mark.django_db


def test_ukrainian_translation_is_active_and_compiled():
    with translation.override("uk"):
        assert translation.gettext("Warehouse") == "Склад"
        assert translation.gettext("Reservations") == "Резервації"
    with translation.override("en"):
        assert translation.gettext("Warehouse") == "Warehouse"


def test_language_switch_changes_ui(client, operator):
    client.force_login(operator)
    assert "Dashboard" in client.get(reverse("inventory:dashboard")).text
    client.post("/i18n/setlang/", {"language": "uk", "next": "/"})
    assert "Панель" in client.get(reverse("inventory:dashboard")).text


def test_accept_language_header(client, operator):
    client.force_login(operator)
    assert "Залишки" in client.get(reverse("inventory:stock-list"), headers={"accept-language": "uk"}).text


def test_translation_catalogue_has_no_missing_entries():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "locale" / "build_translations.py"
    spec = importlib.util.spec_from_file_location("build_translations", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert set(module.extract()) <= set(module.UK)


def test_health_ok(client):
    response = client.get("/health/")
    assert response.status_code == 200 and response.json() == {"status": "ok", "database": "ok", "cache": "ok"}


def test_health_reports_cache_failure(client, monkeypatch):
    def boom(*a, **k):
        raise ConnectionError

    monkeypatch.setattr("config.health.cache.set", boom)
    response = client.get("/health/")
    assert response.status_code == 503 and response.json()["cache"] == "error: ConnectionError"


def test_health_reports_db_failure(client, monkeypatch):
    monkeypatch.setattr("config.health.connection.cursor", lambda: (_ for _ in ()).throw(RuntimeError()))
    response = client.get("/health/")
    assert response.status_code == 503 and response.json()["database"].startswith("error")


def test_request_id_is_echoed_and_logged(client, operator, caplog):
    client.force_login(operator)
    with caplog.at_level(logging.INFO, logger="config.middleware"):
        response = client.get(reverse("inventory:dashboard"), headers={"x-request-id": "abc123"})
    assert response["X-Request-ID"] == "abc123" and "rid=abc123" in caplog.text
    assert client.get("/health/")["X-Request-ID"]  # generated when absent


def test_setup_groups_is_idempotent(capsys):
    call_command("setup_groups")
    call_command("setup_groups")
    from django.contrib.auth.models import Group

    assert set(Group.objects.values_list("name", flat=True)) == {"Warehouse Managers", "Warehouse Operators", "Service Clients"}
    assert Group.objects.get(name="Service Clients").permissions.count() == 3


def test_create_service_account(password):
    call_command("create_service_account", "bookstore", "a-very-long-password")
    user = get_user_model().objects.get(username="bookstore")
    assert user.is_service_account and user.check_password("a-very-long-password")
    assert user.has_perm("inventory.manage_reservations") and not user.has_perm("inventory.add_stockitem")
    call_command("create_service_account", "bookstore", "another-long-password")  # update, no crash
    assert get_user_model().objects.filter(username="bookstore").count() == 1
    with pytest.raises(CommandError):
        call_command("create_service_account", "x", "short")


def test_seed_demo_data():
    call_command("seed_demo_data", "--count", "3")
    call_command("seed_demo_data", "--count", "3")
    from inventory.models import StockItem

    assert StockItem.objects.count() == 3


def test_user_model_str_and_admin_changelist(client, superuser_factory=None):
    user = get_user_model().objects.create_superuser("root", "r@example.com", "x-long-password")
    assert str(user) == "root"
    client.force_login(user)
    for model in ("stockitem", "reservation", "stockmovement"):
        assert client.get(f"/admin/inventory/{model}/").status_code == 200
    assert client.get("/admin/accounts/user/").status_code == 200


def test_json_error_format_is_stable(api_as, service):
    response = api_as(service).post("/api/v1/reservations/", {"order_id": 1, "lines": [{"book_id": 5, "quantity": 1}]}, format="json")
    assert set(json.loads(response.content)) == {"detail", "code", "book_ids"}
