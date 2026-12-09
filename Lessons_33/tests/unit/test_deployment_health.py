"""Deployment and health checks with isolated backing services."""

from unittest.mock import patch

from django.test import Client


def test_health_returns_200_with_database_and_cache(db):
    response = Client().get("/health/")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["cache"] == "ok"
    assert response.json()["database"] == "ok"


def test_health_fails_closed_when_cache_down(db):
    with patch("config.health.cache.set", side_effect=ConnectionError("offline")):
        response = Client().get("/health/")
    assert response.status_code == 503
    assert response.json()["cache"] == "error: ConnectionError"
