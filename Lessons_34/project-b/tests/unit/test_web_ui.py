import pytest
from django.urls import reverse

from inventory import services
from inventory.models import StockItem, StockMovement
from tests.factories import StockItemFactory

pytestmark = pytest.mark.django_db


def login(client, user):
    client.force_login(user)
    return client


@pytest.mark.parametrize("name", ["inventory:dashboard", "inventory:stock-list", "inventory:reservation-list", "inventory:stock-create"])
def test_anonymous_redirected_to_login(client, name):
    response = client.get(reverse(name))
    assert response.status_code == 302 and response.url.startswith(reverse("accounts:login"))


def test_user_without_permission_gets_403(client, outsider):
    assert login(client, outsider).get(reverse("inventory:stock-list")).status_code == 403


def test_dashboard_shows_summary(client, operator):
    StockItemFactory(book_id=1, title="Rare", quantity_on_hand=1, reorder_level=5)
    response = login(client, operator).get(reverse("inventory:dashboard"))
    assert response.status_code == 200 and "Rare" in response.text


def test_stock_list_search_and_low_filter(client, operator):
    StockItemFactory(book_id=1, title="Dune", location="A-1", quantity_on_hand=50)
    StockItemFactory(book_id=2, title="Kobzar", quantity_on_hand=1, reorder_level=5)
    login(client, operator)
    url = reverse("inventory:stock-list")
    assert "Dune" in client.get(url, {"q": "dune"}).text and "Kobzar" not in client.get(url, {"q": "dune"}).text
    assert "Dune" in client.get(url, {"q": "1"}).text  # numeric -> book id
    low = client.get(url, {"low": "1"}).text
    assert "Kobzar" in low and "Dune" not in low


def test_stock_list_pagination(client, operator):
    for i in range(25):
        StockItemFactory(book_id=1000 + i)
    response = login(client, operator).get(reverse("inventory:stock-list"))
    assert response.context["is_paginated"] and len(response.context["object_list"]) == 20
    assert login(client, operator).get(reverse("inventory:stock-list"), {"page": 2}).status_code == 200


def test_detail_lists_movements(client, operator, item):
    services.receive_stock(item, 3, note="truck")
    response = login(client, operator).get(item.get_absolute_url())
    assert response.status_code == 200 and "truck" in response.text


def test_manager_can_create_and_edit(client, manager):
    login(client, manager)
    created = client.post(reverse("inventory:stock-create"), {"book_id": 9, "title": "New", "location": "Z", "reorder_level": 3})
    item = StockItem.objects.get(book_id=9)
    assert created.status_code == 302 and created.url == item.get_absolute_url()
    updated = client.post(reverse("inventory:stock-update", args=[item.pk]), {"book_id": 9, "title": "Renamed", "location": "Z", "reorder_level": 3})
    assert updated.status_code == 302 and StockItem.objects.get(pk=item.pk).title == "Renamed"


def test_operator_cannot_create_or_edit(client, operator, item):
    login(client, operator)
    assert client.get(reverse("inventory:stock-create")).status_code == 403
    assert client.post(reverse("inventory:stock-update", args=[item.pk]), {}).status_code == 403


def test_receive_form(client, operator, item):
    login(client, operator)
    url = reverse("inventory:stock-receive", args=[item.pk])
    assert client.get(url).status_code == 200
    assert client.post(url, {"quantity": 0}).status_code == 200  # form error, nothing saved
    assert client.post(url, {"quantity": 5, "note": "box"}).status_code == 302
    assert StockItem.objects.get(pk=item.pk).quantity_on_hand == 15
    assert StockMovement.objects.get(kind="receipt").created_by == operator


def test_receive_unknown_item_404(client, operator):
    assert login(client, operator).get(reverse("inventory:stock-receive", args=[999])).status_code == 404


def test_service_account_cannot_receive_in_ui(client, service, item):
    assert login(client, service).get(reverse("inventory:stock-receive", args=[item.pk])).status_code == 403


def test_reservation_list_filter(client, operator, item):
    services.reserve(order_id=1, lines=[(1, 1)])
    services.reserve(order_id=2, lines=[(1, 1)])
    services.release(2)
    login(client, operator)
    url = reverse("inventory:reservation-list")
    assert len(client.get(url).context["object_list"]) == 2
    assert [r.order_id for r in client.get(url, {"status": "released"}).context["object_list"]] == [2]
    assert len(client.get(url, {"status": "bogus"}).context["object_list"]) == 2


def test_login_and_logout(client, outsider, password):
    assert client.get(reverse("accounts:login")).status_code == 200
    response = client.post(reverse("accounts:login"), {"username": outsider.username, "password": password})
    assert response.status_code == 302 and response.url == reverse("inventory:dashboard")
    assert client.post(reverse("accounts:logout")).status_code == 302
    assert client.get(reverse("inventory:dashboard")).status_code == 302
    assert client.post(reverse("accounts:login"), {"username": outsider.username, "password": "bad"}).status_code == 200
