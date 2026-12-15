import pytest
import requests
import responses

from inventory import tasks
from inventory.clients import BookstoreClient, BookstoreError, BookstoreUnavailable
from inventory.models import StockItem
from tests.factories import StockItemFactory

BASE = "http://bookstore.test"
pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return BookstoreClient(base_url=BASE, username="svc", password="secret-secret", timeout=(1, 1))


def books_page(ids, nxt=None):
    return {"count": 2, "next": nxt, "results": [{"id": i, "title": f"Book {i}"} for i in ids]}


@responses.activate
def test_iter_books_follows_pagination(client):
    responses.get(f"{BASE}/api/v1/books/", json=books_page([1], nxt="x"), match=[responses.matchers.query_param_matcher({"page": "1", "page_size": "100"})])
    responses.get(f"{BASE}/api/v1/books/", json=books_page([2]), match=[responses.matchers.query_param_matcher({"page": "2", "page_size": "100"})])
    assert [b["id"] for b in client.iter_books()] == [1, 2]


@responses.activate
def test_login_caches_token_and_retries_once_on_401(client):
    responses.post(f"{BASE}/api/auth/token/", json={"access": "tok1", "refresh": "r"})
    responses.get(f"{BASE}/api/protected/", status=401)
    responses.get(f"{BASE}/api/protected/", status=401)
    with pytest.raises(BookstoreError):
        client._send("GET", "/api/protected/")
    # initial login + one re-login after 401, then give up (no infinite loop)
    assert [c.request.url for c in responses.calls].count(f"{BASE}/api/auth/token/") == 2


@responses.activate
def test_authenticated_call_uses_bearer_token(client):
    responses.post(f"{BASE}/api/auth/token/", json={"access": "tok1"})
    responses.get(f"{BASE}/api/ping/", json={"ok": True})
    assert client._send("GET", "/api/ping/") == {"ok": True}
    assert client._send("GET", "/api/ping/") == {"ok": True}
    ping_calls = [c for c in responses.calls if c.request.url.endswith("/api/ping/")]
    assert all(c.request.headers["Authorization"] == "Bearer tok1" for c in ping_calls)
    assert sum(c.request.url.endswith("/token/") for c in responses.calls) == 1  # token cached
    assert ping_calls[0].request.headers["X-Request-ID"]


@responses.activate
@pytest.mark.parametrize("status", [500, 502, 503, 429])
def test_5xx_and_429_are_transient(client, status):
    responses.get(f"{BASE}/api/v1/books/", status=status)
    with pytest.raises(BookstoreUnavailable):
        next(client.iter_books())


@responses.activate
def test_4xx_is_permanent_not_transient(client):
    responses.get(f"{BASE}/api/v1/books/", status=404, body="nope")
    with pytest.raises(BookstoreError) as exc:
        next(client.iter_books())
    assert not isinstance(exc.value, BookstoreUnavailable)


@responses.activate
@pytest.mark.parametrize("error", [requests.ConnectionError("down"), requests.Timeout("slow")])
def test_network_errors_are_transient(client, error):
    responses.get(f"{BASE}/api/v1/books/", body=error)
    with pytest.raises(BookstoreUnavailable):
        next(client.iter_books())


@responses.activate
def test_non_json_body_is_permanent(client):
    responses.get(f"{BASE}/api/v1/books/", body="<html>", status=200)
    with pytest.raises(BookstoreError):
        next(client.iter_books())


def test_login_requires_credentials():
    with pytest.raises(BookstoreError):
        BookstoreClient(base_url=BASE, username="", password="")._login()


@responses.activate
def test_login_without_access_token(client):
    responses.post(f"{BASE}/api/auth/token/", json={})
    with pytest.raises(BookstoreError):
        client._login()


@responses.activate
def test_sync_catalog_task(settings):
    settings.BOOKSTORE_API_URL = BASE
    StockItemFactory(book_id=1, title="Old title")
    StockItemFactory(book_id=2, title="Book 2")
    responses.get(f"{BASE}/api/v1/books/", json={"count": 3, "next": None, "results": [
        {"id": 1, "title": "New title"}, {"id": 2, "title": "Book 2"}, {"id": 3, "title": "Brand new"}]})
    assert tasks.sync_catalog_task() == {"created": 1, "updated": 1}
    assert StockItem.objects.get(book_id=1).title == "New title"
    new = StockItem.objects.get(book_id=3)
    assert (new.title, new.quantity_on_hand) == ("Brand new", 0)


@responses.activate
def test_sync_catalog_without_creating(settings):
    settings.BOOKSTORE_API_URL = BASE
    responses.get(f"{BASE}/api/v1/books/", json={"count": 1, "next": None, "results": [{"id": 9, "title": "X"}]})
    assert tasks.sync_catalog_task(create_missing=False) == {"created": 0, "updated": 0}


@responses.activate
def test_sync_catalog_propagates_transient_errors_for_retry(settings):
    settings.BOOKSTORE_API_URL = BASE
    responses.get(f"{BASE}/api/v1/books/", status=503)
    with pytest.raises(BookstoreUnavailable):
        tasks.sync_catalog_task.run()  # .run: bypass autoretry wrapper, assert the raised error type
    assert tasks.sync_catalog_task.autoretry_for == (BookstoreUnavailable,)


def test_expire_reservations_task(item):
    from datetime import timedelta

    from django.utils import timezone

    from inventory import services
    from inventory.models import Reservation

    services.reserve(order_id=1, lines=[(1, 1)], ttl_minutes=1)
    Reservation.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
    assert tasks.expire_reservations_task() == 1


def test_low_stock_report_task(caplog):
    StockItemFactory(book_id=1, title="Rare", quantity_on_hand=1, reorder_level=5)
    StockItemFactory(book_id=2, title="Plenty", quantity_on_hand=100, reorder_level=5)
    with caplog.at_level("WARNING", logger="inventory"):
        low = tasks.low_stock_report_task()
    assert [row["book_id"] for row in low] == [1]
    assert "LOW STOCK" in caplog.text
