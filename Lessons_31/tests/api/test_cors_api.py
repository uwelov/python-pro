"""CORS (django-cors-headers): дозволені джерела, preflight, лише /api/*."""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db

ALLOWED = "http://localhost:3000"
URL = "/api/v1/books/"


def preflight(api, origin, method="GET", headers="authorization"):
    return api.options(
        URL, HTTP_ORIGIN=origin, HTTP_ACCESS_CONTROL_REQUEST_METHOD=method, HTTP_ACCESS_CONTROL_REQUEST_HEADERS=headers
    )


def test_preflight_from_allowed_origin(api):
    response = preflight(api, ALLOWED)
    assert response.status_code == 200
    assert response["access-control-allow-origin"] == ALLOWED
    assert "authorization" in response["access-control-allow-headers"]
    assert "GET" in response["access-control-allow-methods"]


@pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE"])
def test_preflight_allows_write_methods(api, method):
    assert method in preflight(api, ALLOWED, method=method)["access-control-allow-methods"]


def test_preflight_from_foreign_origin_gets_no_cors_headers(api):
    assert "access-control-allow-origin" not in preflight(api, "https://evil.example")


def test_simple_request_from_allowed_origin_has_header(api):
    response = api.get(URL, HTTP_ORIGIN=ALLOWED)
    assert response.status_code == 200 and response["access-control-allow-origin"] == ALLOWED
    assert "origin" in response["Vary"].lower()


def test_simple_request_from_foreign_origin_has_no_header(api):
    assert "access-control-allow-origin" not in api.get(URL, HTTP_ORIGIN="https://evil.example")


def test_cors_applies_to_auth_endpoints_too(api):
    response = api.options(reverse("api:token_obtain_pair"), HTTP_ORIGIN=ALLOWED,
                           HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST", HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type")
    assert response["access-control-allow-origin"] == ALLOWED


def test_non_api_paths_are_not_cors_enabled(client):
    assert "access-control-allow-origin" not in client.get("/", HTTP_ORIGIN=ALLOWED)


def test_credentials_are_not_allowed_by_default(api):
    assert "access-control-allow-credentials" not in api.get(URL, HTTP_ORIGIN=ALLOWED)


def test_allowed_origins_come_from_settings(api, settings):
    settings.CORS_ALLOWED_ORIGINS = ["https://shop.example"]
    assert api.get(URL, HTTP_ORIGIN="https://shop.example")["access-control-allow-origin"] == "https://shop.example"
    assert "access-control-allow-origin" not in api.get(URL, HTTP_ORIGIN=ALLOWED)


def test_wildcard_is_not_enabled(settings):
    assert getattr(settings, "CORS_ALLOW_ALL_ORIGINS", False) is False
