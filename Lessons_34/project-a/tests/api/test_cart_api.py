"""Cart API: кошик у БД, прив'язаний до користувача; перевірка складу; ізоляція між користувачами."""

from decimal import Decimal

import pytest
from django.urls import reverse

from orders.models import CartItem
from tests.factories import BookFactory, UserFactory

pytestmark = pytest.mark.django_db

LIST = "api:cart-list"


def add(client, book, quantity=1):
    return client.post(reverse(LIST), {"book_id": book.pk, "quantity": quantity})


def test_cart_requires_authentication(api):
    for name in (LIST, "api:cart-summary"):
        assert api.get(reverse(name)).status_code == 401
    assert api.delete(reverse("api:cart-clear")).status_code == 401


def test_add_new_item_returns_201_with_nested_book(api_as, user, book):
    response = add(api_as(user), book, 2)
    assert response.status_code == 201 and response.data["quantity"] == 2
    assert response.data["book"]["title"] == "Дюна" and response.data["line_total"] == "900.00"
    assert CartItem.objects.get().user == user


def test_adding_same_book_increments_quantity(api_as, user, book):
    client = api_as(user)
    add(client, book, 2)
    response = add(client, book, 1)
    assert response.status_code == 200 and response.data["quantity"] == 3
    assert CartItem.objects.count() == 1


def test_cannot_exceed_stock_including_already_added(api_as, user, book2):  # на складі 2
    client = api_as(user)
    assert add(client, book2, 2).status_code == 201
    response = add(client, book2, 1)
    assert response.status_code == 400 and "quantity" in response.data
    assert CartItem.objects.get().quantity == 2


def test_out_of_stock_book_is_rejected(api_as, user):
    response = add(api_as(user), BookFactory(stock=0))
    assert response.status_code == 400 and "book_id" in response.data


@pytest.mark.parametrize("body", [{}, {"book_id": 999999}, {"book_id": "x"}])
def test_add_validation(api_as, user, body):
    assert api_as(user).post(reverse(LIST), body).status_code == 400


def test_quantity_must_be_positive(api_as, user, book):
    assert add(api_as(user), book, 0).status_code == 400


def test_patch_sets_quantity_and_respects_stock(api_as, user, book):
    client = api_as(user)
    item_id = add(client, book, 1).data["id"]
    url = reverse("api:cart-detail", args=[item_id])
    assert client.patch(url, {"quantity": 4}).data["quantity"] == 4
    assert client.patch(url, {"quantity": 99}).status_code == 400  # на складі 5


def test_patch_cannot_swap_the_book(api_as, user, book, book2):
    client = api_as(user)
    item_id = add(client, book, 1).data["id"]
    client.patch(reverse("api:cart-detail", args=[item_id]), {"book_id": book2.pk, "quantity": 1})
    assert CartItem.objects.get().book == book


def test_put_is_not_allowed(api_as, user, book):
    item_id = add(api_as(user), book).data["id"]
    assert api_as(user).put(reverse("api:cart-detail", args=[item_id]), {"quantity": 1}).status_code == 405


def test_delete_item_and_clear(api_as, user, book, book2):
    client = api_as(user)
    first, second = add(client, book).data["id"], add(client, book2).data["id"]
    assert client.delete(reverse("api:cart-detail", args=[first])).status_code == 204
    assert [i["id"] for i in client.get(reverse(LIST)).data] == [second]
    assert client.delete(reverse("api:cart-clear")).status_code == 204
    assert client.get(reverse(LIST)).data == []


def test_summary_totals(api_as, user, book, book2):
    client = api_as(user)
    add(client, book, 2), add(client, book2, 1)  # 900.00 + 150.50
    data = client.get(reverse("api:cart-summary")).data
    assert (data["distinct_items"], data["total_quantity"]) == (2, 3)
    assert Decimal(data["total_price"]) == Decimal("1050.50")


def test_summary_of_empty_cart(api_as, user):
    assert api_as(user).get(reverse("api:cart-summary")).data == {"distinct_items": 0, "total_quantity": 0, "total_price": "0.00"}


def test_carts_are_isolated_between_users(api_as, user, other_user, book):
    item_id = add(api_as(user), book).data["id"]
    other = api_as(other_user)
    assert other.get(reverse(LIST)).data == []
    url = reverse("api:cart-detail", args=[item_id])
    assert other.get(url).status_code == 404 and other.delete(url).status_code == 404
    assert other.patch(url, {"quantity": 2}).status_code == 404


def test_clear_only_affects_own_cart(api_as, user, other_user, book):
    add(api_as(user), book), add(api_as(other_user), book)
    api_as(user).delete(reverse("api:cart-clear"))
    assert CartItem.objects.get().user == other_user
