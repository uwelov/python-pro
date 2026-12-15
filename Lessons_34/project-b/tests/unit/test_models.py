import pytest
from django.db import IntegrityError, transaction

from inventory.models import Reservation, StockItem, StockMovement
from tests.factories import StockItemFactory

pytestmark = pytest.mark.django_db


def test_available_and_is_low():
    item = StockItemFactory(quantity_on_hand=10, quantity_reserved=4, reorder_level=6)
    assert item.available == 6
    assert item.is_low is True
    item.reorder_level = 5
    assert item.is_low is False


def test_str_and_absolute_url():
    item = StockItemFactory(book_id=7, title="Dune")
    assert str(item) == "#7 Dune"
    assert item.get_absolute_url() == f"/stock/{item.pk}/"


def test_db_forbids_reserved_above_on_hand():
    with pytest.raises(IntegrityError), transaction.atomic():
        StockItemFactory(quantity_on_hand=1, quantity_reserved=2)


def test_book_id_is_unique():
    StockItemFactory(book_id=5)
    with pytest.raises(IntegrityError), transaction.atomic():
        StockItemFactory(book_id=5)


def test_reservation_and_movement_str():
    reservation = Reservation(order_id=3, status=Reservation.Status.ACTIVE)
    assert "order #3" in str(reservation)
    assert reservation.is_active
    item = StockItemFactory()
    movement = StockMovement.objects.create(stock_item=item, kind="receipt", delta_on_hand=5)
    assert str(movement) == "receipt +5/+0"
    assert str(StockItem.objects.get(pk=item.pk)) .startswith("#")
