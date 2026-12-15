import pytest
import requests
import responses

from orders.warehouse import (
    WarehouseClient, WarehouseError, WarehouseNotFound, WarehouseRejected, WarehouseUnavailable,
)

from .conftest import WAREHOUSE

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return WarehouseClient()


def test_reserve_sends_bearer_token_and_request_id(client, mock_warehouse):
    mock_warehouse.post(f"{WAREHOUSE}/api/v1/reservations/", json={"status": "active"}, status=201)
    assert client.reserve(7, [(1, 2), (3, 1)]) == {"status": "active"}
    request = mock_warehouse.calls[-1].request
    assert request.headers["Authorization"] == "Bearer tok" and request.headers["X-Request-ID"]
    assert request.body == b'{"order_id": 7, "lines": [{"book_id": 1, "quantity": 2}, {"book_id": 3, "quantity": 1}]}'


def test_token_is_cached_between_calls(client, mock_warehouse):
    mock_warehouse.post(f"{WAREHOUSE}/api/v1/reservations/7/commit/", json={})
    client.commit(7)
    client.commit(7)
    assert sum(c.request.url.endswith("/api/auth/token/") for c in mock_warehouse.calls) == 1


def test_expired_token_triggers_exactly_one_relogin(client, mock_warehouse):
    mock_warehouse.post(f"{WAREHOUSE}/api/v1/reservations/7/release/", status=401, json={})
    mock_warehouse.post(f"{WAREHOUSE}/api/v1/reservations/7/release/", json={"status": "released"})
    assert client.release(7) == {"status": "released"}
    assert sum(c.request.url.endswith("/api/auth/token/") for c in mock_warehouse.calls) == 2


def test_persistent_401_gives_up(client, mock_warehouse):
    mock_warehouse.post(f"{WAREHOUSE}/api/v1/reservations/7/release/", status=401, json={})
    with pytest.raises(WarehouseError) as exc:
        client.release(7)
    assert not isinstance(exc.value, (WarehouseUnavailable, WarehouseRejected))


@pytest.mark.parametrize("status", [500, 502, 503, 429])
def test_server_errors_are_transient(client, mock_warehouse, status):
    mock_warehouse.post(f"{WAREHOUSE}/api/v1/reservations/", status=status, json={})
    with pytest.raises(WarehouseUnavailable):
        client.reserve(1, [(1, 1)])


@pytest.mark.parametrize("error", [requests.ConnectionError("down"), requests.Timeout("slow")])
def test_network_errors_are_transient(client, mock_warehouse, error):
    mock_warehouse.post(f"{WAREHOUSE}/api/v1/reservations/", body=error)
    with pytest.raises(WarehouseUnavailable):
        client.reserve(1, [(1, 1)])


def test_business_rejection_carries_code_and_payload(client, mock_warehouse):
    body = {"detail": "Insufficient stock", "code": "insufficient_stock", "shortages": [{"book_id": 1}]}
    mock_warehouse.post(f"{WAREHOUSE}/api/v1/reservations/", status=409, json=body)
    with pytest.raises(WarehouseRejected) as exc:
        client.reserve(1, [(1, 99)])
    assert exc.value.code == "insufficient_stock" and exc.value.payload["shortages"] == [{"book_id": 1}]
    assert not isinstance(exc.value, WarehouseUnavailable)


def test_404_is_not_found(client, mock_warehouse):
    mock_warehouse.post(f"{WAREHOUSE}/api/v1/reservations/9/release/", status=404, json={"code": "reservation_not_found"})
    with pytest.raises(WarehouseNotFound):
        client.release(9)


def test_other_4xx_and_non_json(client, mock_warehouse):
    mock_warehouse.post(f"{WAREHOUSE}/api/v1/reservations/9/commit/", status=403, json={})
    with pytest.raises(WarehouseError):
        client.commit(9)
    mock_warehouse.post(f"{WAREHOUSE}/api/v1/reservations/10/commit/", status=200, body="<html>")
    with pytest.raises(WarehouseError):
        client.commit(10)
    mock_warehouse.post(f"{WAREHOUSE}/api/v1/reservations/11/commit/", status=400, body="<html>")
    with pytest.raises(WarehouseRejected):
        client.commit(11)


def test_availability_maps_rows_by_book_id(client, mock_warehouse):
    mock_warehouse.get(f"{WAREHOUSE}/api/v1/stock/availability/", json=[{"book_id": 1, "available": 4}, {"book_id": 2, "available": 0}])
    assert client.availability([1, 2, 3]) == {1: {"book_id": 1, "available": 4}, 2: {"book_id": 2, "available": 0}}
    assert "book_ids=1%2C2%2C3" in mock_warehouse.calls[-1].request.url


def test_login_misconfiguration(settings):
    settings.WAREHOUSE_API_USER = ""
    with responses.RequestsMock():
        with pytest.raises(WarehouseError):
            WarehouseClient().commit(1)


def test_login_without_access_token(client, mock_warehouse):
    mock_warehouse.replace(responses.POST, f"{WAREHOUSE}/api/auth/token/", json={})
    with pytest.raises(WarehouseError):
        client.commit(1)
