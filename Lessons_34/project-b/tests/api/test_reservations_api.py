import pytest

pytestmark = pytest.mark.django_db


def payload(order_id=1, lines=None):
    return {"order_id": order_id, "lines": [{"book_id": b, "quantity": q} for b, q in (lines or {1: 2}).items()]}


@pytest.fixture
def client(api_as, service):
    return api_as(service)


def test_create_returns_201_then_200(client, item):
    first = client.post("/api/v1/reservations/", payload(), format="json")
    second = client.post("/api/v1/reservations/", payload(), format="json")
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.data["status"] == "active" and first.data["lines"] == [{"book_id": 1, "quantity": 2}]
    assert client.get("/api/v1/stock/availability/?book_ids=1").data[0]["reserved"] == 2


def test_insufficient_stock_409_with_details(client, item):
    response = client.post("/api/v1/reservations/", payload(lines={1: 50}), format="json")
    assert response.status_code == 409
    assert response.data["code"] == "insufficient_stock"
    assert response.data["shortages"] == [{"book_id": 1, "requested": 50, "available": 10}]


def test_unknown_book_422(client, item):
    response = client.post("/api/v1/reservations/", payload(lines={999: 1}), format="json")
    assert response.status_code == 422 and response.data["book_ids"] == [999]


@pytest.mark.parametrize("body", [{}, {"order_id": 1}, {"order_id": 1, "lines": []},
                                  {"order_id": 0, "lines": [{"book_id": 1, "quantity": 1}]},
                                  {"order_id": 1, "lines": [{"book_id": 1, "quantity": 0}]}])
def test_validation_errors(client, item, body):
    assert client.post("/api/v1/reservations/", body, format="json").status_code == 400


def test_commit_then_state_errors(client, item):
    client.post("/api/v1/reservations/", payload(), format="json")
    committed = client.post("/api/v1/reservations/1/commit/")
    assert committed.status_code == 200 and committed.data["status"] == "committed"
    assert client.post("/api/v1/reservations/1/commit/").status_code == 200  # idempotent
    released = client.post("/api/v1/reservations/1/release/")
    assert released.status_code == 409 and released.data["code"] == "invalid_state"
    stock = client.get("/api/v1/stock/availability/?book_ids=1").data[0]
    assert (stock["on_hand"], stock["reserved"]) == (8, 0)


def test_release(client, item):
    client.post("/api/v1/reservations/", payload(), format="json")
    assert client.post("/api/v1/reservations/1/release/").data["status"] == "released"
    assert client.get("/api/v1/stock/availability/?book_ids=1").data[0]["available"] == 10
    assert client.post("/api/v1/reservations/", payload(), format="json").status_code == 409  # final


def test_unknown_reservation_404(client):
    assert client.post("/api/v1/reservations/777/commit/").status_code == 404
    assert client.post("/api/v1/reservations/777/release/").data["code"] == "reservation_not_found"
    assert client.get("/api/v1/reservations/777/").status_code == 404


def test_list_and_retrieve(client, item, item2):
    client.post("/api/v1/reservations/", payload(1, {1: 1, 2: 1}), format="json")
    client.post("/api/v1/reservations/", payload(2, {1: 1}), format="json")
    client.post("/api/v1/reservations/2/release/")
    assert client.get("/api/v1/reservations/").data["count"] == 2
    assert client.get("/api/v1/reservations/?status=released").data["count"] == 1
    assert len(client.get("/api/v1/reservations/1/").data["lines"]) == 2


def test_custom_ttl(client, item):
    from django.utils import timezone

    data = client.post("/api/v1/reservations/", {**payload(), "ttl_minutes": 5}, format="json").data
    from datetime import datetime

    delta = datetime.fromisoformat(data["expires_at"].replace("Z", "+00:00")) - timezone.now()
    assert 4 * 60 < delta.total_seconds() <= 5 * 60
