import pytest
from rest_framework.test import APIClient

from tests.factories import BookFactory

from .conftest import WAREHOUSE

pytestmark = pytest.mark.django_db
AVAIL = f"{WAREHOUSE}/api/v1/stock/availability/"


@pytest.fixture
def api():
    return APIClient()


def test_availability_from_warehouse_and_cached(api, mock_warehouse):
    book = BookFactory(stock=99)
    mock_warehouse.get(AVAIL, json=[{"book_id": book.pk, "on_hand": 5, "reserved": 2, "available": 3}])
    first = api.get(f"/api/v1/books/{book.pk}/availability/")
    second = api.get(f"/api/v1/books/{book.pk}/availability/")
    assert first.data == {"book_id": book.pk, "available": 3, "in_stock": True, "source": "warehouse"} == second.data
    assert len([c for c in mock_warehouse.calls if c.request.url.startswith(AVAIL)]) == 1  # другий — з кешу


def test_zero_available_means_out_of_stock(api, mock_warehouse):
    book = BookFactory(stock=5)
    mock_warehouse.get(AVAIL, json=[{"book_id": book.pk, "available": 0}])
    assert api.get(f"/api/v1/books/{book.pk}/availability/").data["in_stock"] is False


def test_falls_back_to_local_stock_when_warehouse_is_down(api, mock_warehouse, caplog):
    book = BookFactory(stock=7)
    mock_warehouse.get(AVAIL, status=503, json={})
    with caplog.at_level("WARNING", logger="api.views"):
        response = api.get(f"/api/v1/books/{book.pk}/availability/")
    assert response.status_code == 200
    assert response.data == {"book_id": book.pk, "available": 7, "in_stock": True, "source": "local"}
    assert "Склад недоступний" in caplog.text


def test_falls_back_when_book_unknown_to_warehouse(api, mock_warehouse):
    book = BookFactory(stock=4)
    mock_warehouse.get(AVAIL, json=[])
    assert api.get(f"/api/v1/books/{book.pk}/availability/").data["source"] == "local"


def test_local_source_when_integration_disabled(api, settings):
    settings.WAREHOUSE_ENABLED = False
    book = BookFactory(stock=0)
    assert api.get(f"/api/v1/books/{book.pk}/availability/").data == {
        "book_id": book.pk, "available": 0, "in_stock": False, "source": "local"}


def test_unknown_book_is_404(api):
    assert api.get("/api/v1/books/999999/availability/").status_code == 404


def test_order_api_exposes_warehouse_status(mock_warehouse, django_capture_on_commit_callbacks):
    from tests.factories import UserFactory

    user = UserFactory()
    book = BookFactory(stock=5)
    mock_warehouse.post(f"{WAREHOUSE}/api/v1/reservations/", json={}, status=201)
    client = APIClient()
    client.force_authenticate(user)
    client.post("/api/v1/cart/", {"book_id": book.pk, "quantity": 1}, format="json")
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post("/api/v1/orders/", {"full_name": "A", "email": "a@example.com"}, format="json")
    assert response.status_code == 201, response.data
    assert client.get(f"/api/v1/orders/{response.data['id']}/").data["warehouse_status"] == "reserved"
