"""Throttling: ліміти для анонімів, користувачів та «scoped» ліміти auth/orders."""

import pytest
from django.urls import reverse
from rest_framework.throttling import SimpleRateThrottle

from tests.factories import UserFactory

pytestmark = pytest.mark.django_db

RATES = {"anon": "1000/hour", "user": "1000/hour", "auth": "1000/minute", "orders": "1000/hour"}


@pytest.fixture
def rates(monkeypatch):
    """rates(anon="3/hour", ...) — підміняє ліміти (DRF читає їх з класу SimpleRateThrottle)."""
    def _set(**overrides):
        monkeypatch.setattr(SimpleRateThrottle, "THROTTLE_RATES", {**RATES, **overrides})
    return _set


def test_default_rates_are_configured(settings):
    configured = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    assert set(configured) == {"anon", "user", "auth", "orders"}
    assert configured["auth"].endswith("/minute")  # вхід — найсуворіший ліміт


def test_anonymous_is_throttled_after_limit(api, rates):
    rates(anon="3/hour")
    url = reverse("api:book-list")
    assert [api.get(url).status_code for _ in range(3)] == [200, 200, 200]
    blocked = api.get(url)
    assert blocked.status_code == 429 and int(blocked["Retry-After"]) > 0


def test_anonymous_limit_is_per_ip(api, rates):
    rates(anon="1/hour")
    url = reverse("api:book-list")
    assert api.get(url, REMOTE_ADDR="10.0.0.1").status_code == 200
    assert api.get(url, REMOTE_ADDR="10.0.0.1").status_code == 429
    assert api.get(url, REMOTE_ADDR="10.0.0.2").status_code == 200


def test_authenticated_user_uses_user_rate_not_anon(api_as, user, rates):
    rates(anon="1/hour", user="3/hour")
    client = api_as(user)
    assert [client.get(reverse("api:cart-list")).status_code for _ in range(3)] == [200, 200, 200]
    assert client.get(reverse("api:cart-list")).status_code == 429


def test_user_limits_are_independent(api_as, user, other_user, rates):
    rates(user="1/hour")
    assert api_as(user).get(reverse("api:cart-list")).status_code == 200
    assert api_as(user).get(reverse("api:cart-list")).status_code == 429
    assert api_as(other_user).get(reverse("api:cart-list")).status_code == 200


def test_login_attempts_are_throttled(api, user, rates):
    rates(auth="3/minute")
    url = reverse("api:token_obtain_pair")
    codes = [api.post(url, {"username": user.username, "password": "wrong"}).status_code for _ in range(4)]
    assert codes == [401, 401, 401, 429]  # перебір паролів зупиняється


def test_token_refresh_has_its_own_throttle(api, rates):
    rates(auth="2/minute")
    url = reverse("api:token_refresh")
    assert [api.post(url, {"refresh": "x"}).status_code for _ in range(3)] == [401, 401, 429]


def test_order_actions_are_throttled(api_as, user, rates):
    rates(orders="2/hour")
    client = api_as(user)
    body = {"full_name": "A", "email": "a@b.com"}
    assert [client.post(reverse("api:order-list"), body).status_code for _ in range(3)] == [400, 400, 429]


def test_reading_orders_is_not_subject_to_order_scope(api_as, user, rates):
    rates(orders="1/hour")
    client = api_as(user)
    assert [client.get(reverse("api:order-list")).status_code for _ in range(3)] == [200, 200, 200]


def test_throttled_message_is_fully_translated(api, rates):
    rates(anon="1/hour")
    api.get(reverse("api:book-list"))
    en = api.get(reverse("api:book-list"), HTTP_ACCEPT_LANGUAGE="en")
    uk = api.get(reverse("api:book-list"))
    assert en.status_code == uk.status_code == 429
    assert en.data["detail"].startswith("Too many requests. Try again in ")
    assert uk.data["detail"].startswith("Забагато запитів. Повторіть спробу через ")
    assert "Expected available" not in uk.data["detail"]  # без суміші мов
