"""API-документація (drf-spectacular): /api/docs/, /api/redoc/, /api/schema/."""

import pytest
import yaml
from django.core.management import call_command
from django.urls import reverse

pytestmark = pytest.mark.django_db

EXPECTED_PATHS = {
    "/api/auth/token/", "/api/auth/token/refresh/", "/api/auth/token/verify/", "/api/auth/token/blacklist/",
    "/api/v1/books/", "/api/v1/books/{id}/", "/api/v1/books/{id}/availability/", "/api/v1/categories/", "/api/v1/categories/{slug}/",
    "/api/v1/orders/", "/api/v1/orders/{id}/", "/api/v1/orders/{id}/cancel/", "/api/v1/orders/{id}/pay/",
    "/api/v1/cart/", "/api/v1/cart/{id}/", "/api/v1/cart/summary/", "/api/v1/cart/clear/",
}


@pytest.fixture
def schema(api):
    return yaml.safe_load(api.get("/api/schema/").content)


def test_docs_url_is_exactly_api_docs():
    assert reverse("api:docs") == "/api/docs/"


def test_swagger_ui_is_served(api):
    response = api.get("/api/docs/")
    body = response.content.decode()
    assert response.status_code == 200 and "swagger" in body.lower() and "/api/schema/" in body


def test_swagger_assets_are_served_locally_not_from_cdn(api):
    body = api.get("/api/docs/").content.decode()
    assert "cdn.jsdelivr" not in body and "/static/drf_spectacular_sidecar/" in body


def test_redoc_is_served(api):
    assert api.get("/api/redoc/").status_code == 200


def test_docs_are_public(api):
    assert all(api.get(path).status_code == 200 for path in ("/api/docs/", "/api/redoc/", "/api/schema/"))


def test_schema_lists_every_endpoint(schema):
    assert set(schema["paths"]) == EXPECTED_PATHS
    assert schema["openapi"].startswith("3.")


def test_schema_describes_jwt_security(schema):
    assert schema["components"]["securitySchemes"]["jwtAuth"] == {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
    assert {"jwtAuth": []} in schema["paths"]["/api/v1/cart/"]["get"]["security"]


def test_schema_documents_filters_and_pagination(schema):
    params = {p["name"] for p in schema["paths"]["/api/v1/books/"]["get"]["parameters"]}
    assert {"page", "page_size", "search", "ordering", "category", "price_min", "price_max", "in_stock"} <= params


def test_schema_has_tags_and_custom_actions(schema):
    assert {t["name"] for t in schema["tags"]} == {"auth", "books", "categories", "cart", "orders"}
    assert "post" in schema["paths"]["/api/v1/orders/{id}/pay/"]
    assert set(schema["paths"]["/api/v1/cart/clear/"]) == {"delete"}


def test_schema_is_valid_and_warning_free(tmp_path):
    # --fail-on-warn: будь-яке попередження генератора (неоднозначний тип, відсутній серіалізатор) валить тест
    call_command("spectacular", "--validate", "--fail-on-warn", "--file", str(tmp_path / "schema.yml"))
    assert (tmp_path / "schema.yml").stat().st_size > 1000


def test_api_root_lists_resources(api):
    data = api.get("/api/v1/").data
    assert set(data) == {"books", "categories", "orders", "cart"}


def test_browsable_api_renders_html(api, book):
    response = api.get("/api/v1/books/", HTTP_ACCEPT="text/html")
    assert response.status_code == 200 and "text/html" in response["Content-Type"]
