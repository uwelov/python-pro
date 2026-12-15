import pytest

from inventory.models import StockItem, StockMovement

pytestmark = pytest.mark.django_db


def test_manager_crud(api_as, manager):
    client = api_as(manager)
    created = client.post("/api/v1/stock/", {"book_id": 77, "title": "New", "initial_quantity": 12, "location": "B-1"}, format="json")
    assert created.status_code == 201
    assert created.data["quantity_on_hand"] == 12 and created.data["available"] == 12
    assert StockMovement.objects.filter(kind="receipt", note="initial stock").exists()
    pk = created.data["id"]
    patched = client.patch(f"/api/v1/stock/{pk}/", {"title": "Renamed", "quantity_on_hand": 999, "initial_quantity": 50}, format="json")
    assert patched.status_code == 200 and patched.data["title"] == "Renamed"
    assert patched.data["quantity_on_hand"] == 12  # quantities are read-only on update
    assert client.delete(f"/api/v1/stock/{pk}/").status_code == 204


def test_create_without_initial_quantity(api_as, manager):
    response = api_as(manager).post("/api/v1/stock/", {"book_id": 5}, format="json")
    assert response.status_code == 201 and response.data["quantity_on_hand"] == 0


def test_duplicate_book_id_is_400(api_as, manager, item):
    assert api_as(manager).post("/api/v1/stock/", {"book_id": item.book_id}, format="json").status_code == 400


def test_list_filter_search_and_pagination(api_as, manager, item, item2):
    client = api_as(manager)
    assert client.get("/api/v1/stock/").data["count"] == 2
    assert client.get("/api/v1/stock/?book_id=2").data["count"] == 1
    assert client.get("/api/v1/stock/?search=dune").data["results"][0]["book_id"] == 1
    assert client.get("/api/v1/stock/?ordering=-quantity_on_hand").data["results"][0]["book_id"] == 1


def test_receive_endpoint(api_as, operator, item):
    response = api_as(operator).post(f"/api/v1/stock/{item.pk}/receive/", {"quantity": 5, "note": "truck"}, format="json")
    assert response.status_code == 200 and response.data["quantity_on_hand"] == 15
    assert api_as(operator).post(f"/api/v1/stock/{item.pk}/receive/", {"quantity": 0}, format="json").status_code == 400
    assert StockItem.objects.get(pk=item.pk).quantity_on_hand == 15


def test_availability_bulk(api_as, service, item, item2):
    response = api_as(service).get("/api/v1/stock/availability/?book_ids=2,1,1,999")
    assert response.status_code == 200
    assert [row["book_id"] for row in response.data] == [2, 1]
    assert response.data[1] == {"book_id": 1, "on_hand": 10, "reserved": 0, "available": 10}


@pytest.mark.parametrize("query,message", [("", "required"), ("?book_ids=", "required"), ("?book_ids=a,b", "integers"),
                                            ("?book_ids=" + ",".join(map(str, range(101))), "At most")])
def test_availability_validation(api_as, service, query, message):
    response = api_as(service).get("/api/v1/stock/availability/" + query)
    assert response.status_code == 400 and message in str(response.data["book_ids"])


def test_availability_reflects_reservation_after_cache(api_as, service, item, django_capture_on_commit_callbacks):
    client = api_as(service)
    assert client.get("/api/v1/stock/availability/?book_ids=1").data[0]["available"] == 10
    # cache invalidation is registered with transaction.on_commit; the test DB transaction never commits
    with django_capture_on_commit_callbacks(execute=True):
        client.post("/api/v1/reservations/", {"order_id": 1, "lines": [{"book_id": 1, "quantity": 4}]}, format="json")
    assert client.get("/api/v1/stock/availability/?book_ids=1").data[0]["available"] == 6
