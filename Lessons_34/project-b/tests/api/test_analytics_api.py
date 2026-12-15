import pytest

from inventory import services
from tests.factories import StockItemFactory

pytestmark = pytest.mark.django_db


def test_summary(api_as, operator):
    StockItemFactory(book_id=1, title="A", quantity_on_hand=10, reorder_level=2)
    StockItemFactory(book_id=2, title="B", quantity_on_hand=3, reorder_level=5)
    services.reserve(order_id=1, lines=[(1, 4)])
    data = api_as(operator).get("/api/v1/analytics/summary/").data
    assert (data["items"], data["units_on_hand"], data["units_reserved"], data["units_available"]) == (2, 13, 4, 9)
    assert [row["book_id"] for row in data["low_stock"]] == [2]
    assert data["reservations"]["active"] == 1 and data["movements_last_7_days"]["reserve"] == 1


def test_summary_is_cached_then_invalidated(api_as, operator, django_capture_on_commit_callbacks):
    item = StockItemFactory(book_id=1, quantity_on_hand=5)
    client = api_as(operator)
    assert client.get("/api/v1/analytics/summary/").data["units_on_hand"] == 5
    item.quantity_on_hand = 50
    item.save()
    assert client.get("/api/v1/analytics/summary/").data["units_on_hand"] == 5  # cached
    with django_capture_on_commit_callbacks(execute=True):
        services.receive_stock(item, 1)
    assert client.get("/api/v1/analytics/summary/").data["units_on_hand"] == 51


def test_empty_summary(api_as, operator):
    data = api_as(operator).get("/api/v1/analytics/summary/").data
    assert data["items"] == 0 and data["units_available"] == 0 and data["low_stock"] == []
