"""Фікстури для API-тестів (DRF APIClient + справжні JWT-токени)."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import Group
from django.core.cache import cache
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    """Лічильники throttling лежать у кеші — без очищення тести впливали б один на одного."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api():
    """Анонімний APIClient."""
    return APIClient()


@pytest.fixture
def api_as():
    """api_as(user) -> новий APIClient із справжнім JWT access-токеном цього користувача."""
    def _make(user):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")
        return client
    return _make


@pytest.fixture
def staff(superuser):
    """Адміністратор (is_staff=True, is_superuser=True)."""
    return superuser


@pytest.fixture
def librarian2(groups, db):
    """Другий бібліотекар — для перевірки, що чужі книги змінювати не можна."""
    from tests.factories import UserFactory
    user = UserFactory()
    user.groups.add(Group.objects.get(name="Бібліотекарі"))
    return user
