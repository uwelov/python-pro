"""End-to-end flow of what ProjectA does with the API (JWT login included)."""

import pytest
from rest_framework.test import APIClient

from tests.factories import StockItemFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def bookstore(service, password):
    """An API client that authenticates exactly like ProjectA: username/password -> JWT."""
    client = APIClient()
    token = client.post("/api/auth/token/", {"username": service.username, "password": password}).data["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


def lines(**kw):
    return [{"book_id": int(k[1:]), "quantity": v} for k, v in kw.items()]


def stock(client, book_id):
    return client.get(f"/api/v1/stock/availability/?book_ids={book_id}").data[0]


def test_paid_order_flow(bookstore):
    StockItemFactory(book_id=1, quantity_on_hand=5)
    assert bookstore.post("/api/v1/reservations/", {"order_id": 10, "lines": lines(b1=3)}, format="json").status_code == 201
    # a second customer cannot take what is reserved
    rejected = bookstore.post("/api/v1/reservations/", {"order_id": 11, "lines": lines(b1=3)}, format="json")
    assert rejected.status_code == 409 and rejected.data["shortages"][0]["available"] == 2
    assert bookstore.post("/api/v1/reservations/10/commit/").status_code == 200
    final = StockItemFactory._meta.model.objects.get(book_id=1)
    assert (final.quantity_on_hand, final.quantity_reserved) == (2, 0)


def test_cancelled_order_frees_stock_for_next_customer(bookstore):
    StockItemFactory(book_id=1, quantity_on_hand=5)
    bookstore.post("/api/v1/reservations/", {"order_id": 10, "lines": lines(b1=5)}, format="json")
    assert bookstore.post("/api/v1/reservations/11/release/").status_code == 404
    assert bookstore.post("/api/v1/reservations/10/release/").status_code == 200
    assert bookstore.post("/api/v1/reservations/", {"order_id": 11, "lines": lines(b1=5)}, format="json").status_code == 201


def test_multi_book_order_is_all_or_nothing(bookstore):
    StockItemFactory(book_id=1, quantity_on_hand=5)
    StockItemFactory(book_id=2, quantity_on_hand=1)
    response = bookstore.post("/api/v1/reservations/", {"order_id": 1, "lines": lines(b1=2, b2=2)}, format="json")
    assert response.status_code == 409
    assert stock(bookstore, 1)["reserved"] == 0 and stock(bookstore, 2)["reserved"] == 0
