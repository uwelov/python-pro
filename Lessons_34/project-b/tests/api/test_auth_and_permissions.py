import pytest
from django.urls import reverse
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def test_jwt_flow(service, password):
    client = APIClient()
    response = client.post(reverse("api:token_obtain_pair"), {"username": service.username, "password": password})
    assert response.status_code == 200 and {"access", "refresh"} <= set(response.data)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
    assert client.get("/api/v1/stock/").status_code == 200
    refreshed = client.post(reverse("api:token_refresh"), {"refresh": response.data["refresh"]})
    assert refreshed.status_code == 200
    assert client.post(reverse("api:token_verify"), {"token": refreshed.data["access"]}).status_code == 200
    # the rotated-out refresh token is blacklisted
    assert client.post(reverse("api:token_refresh"), {"refresh": response.data["refresh"]}).status_code == 401


def test_logout_blacklists_refresh(service, password):
    client = APIClient()
    tokens = client.post(reverse("api:token_obtain_pair"), {"username": service.username, "password": password}).data
    assert client.post(reverse("api:token_blacklist"), {"refresh": tokens["refresh"]}).status_code == 200
    assert client.post(reverse("api:token_refresh"), {"refresh": tokens["refresh"]}).status_code == 401


def test_bad_credentials(service):
    response = APIClient().post(reverse("api:token_obtain_pair"), {"username": service.username, "password": "nope"})
    assert response.status_code == 401


@pytest.mark.parametrize("url", ["/api/v1/stock/", "/api/v1/reservations/", "/api/v1/analytics/summary/"])
def test_anonymous_is_rejected(api, url):
    assert api.get(url).status_code == 401


@pytest.mark.parametrize("url", ["/api/v1/stock/", "/api/v1/reservations/", "/api/v1/analytics/summary/"])
def test_user_without_group_is_forbidden(api_as, outsider, url):
    assert api_as(outsider).get(url).status_code == 403


def test_service_account_matrix(api_as, service, item):
    client = api_as(service)
    assert client.get("/api/v1/stock/").status_code == 200  # read stock
    assert client.post("/api/v1/stock/", {"book_id": 50}, format="json").status_code == 403  # no write
    assert client.post(f"/api/v1/stock/{item.pk}/receive/", {"quantity": 1}, format="json").status_code == 403
    assert client.post("/api/v1/reservations/", {"order_id": 1, "lines": [{"book_id": 1, "quantity": 1}]}, format="json").status_code == 201


def test_operator_can_receive_but_not_reserve(api_as, operator, item):
    client = api_as(operator)
    assert client.post(f"/api/v1/stock/{item.pk}/receive/", {"quantity": 2}, format="json").status_code == 200
    assert client.post("/api/v1/reservations/", {"order_id": 1, "lines": [{"book_id": 1, "quantity": 1}]}, format="json").status_code == 403
    assert client.delete(f"/api/v1/stock/{item.pk}/").status_code == 403


def test_docs_are_public(api):
    assert api.get("/api/schema/").status_code == 200
    assert api.get("/api/docs/").status_code == 200


def test_schema_and_swagger(api_as, manager):
    client = api_as(manager)
    schema = client.get("/api/schema/")
    assert schema.status_code == 200
    assert b"/api/v1/reservations/" in schema.content
    assert client.get("/api/docs/").status_code == 200
    assert client.get("/api/redoc/").status_code == 200
