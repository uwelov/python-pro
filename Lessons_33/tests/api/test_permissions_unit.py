"""Unit-тести кастомних permission-класів (без HTTP)."""

from types import SimpleNamespace

import pytest
from django.contrib.auth.models import AnonymousUser

from api.permissions import IsAdminOrReadOnly, IsOwnerOrReadOnly
from tests.factories import BookFactory, OrderFactory, SuperuserFactory, UserFactory

pytestmark = pytest.mark.django_db


def req(method, user):
    return SimpleNamespace(method=method, user=user)


@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS"])
def test_owner_or_read_only_allows_anyone_to_read(method):
    book = BookFactory(created_by=UserFactory())
    assert IsOwnerOrReadOnly().has_object_permission(req(method, AnonymousUser()), SimpleNamespace(), book)


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_owner_or_read_only_write_requires_owner(method):
    owner, stranger = UserFactory(), UserFactory()
    book = BookFactory(created_by=owner)
    permission, view = IsOwnerOrReadOnly(), SimpleNamespace()
    assert permission.has_object_permission(req(method, owner), view, book) is True
    assert permission.has_object_permission(req(method, stranger), view, book) is False
    assert permission.has_object_permission(req(method, AnonymousUser()), view, book) is False


def test_owner_or_read_only_object_without_owner_is_not_writable():
    book = BookFactory(created_by=None)
    assert not IsOwnerOrReadOnly().has_object_permission(req("PATCH", UserFactory()), SimpleNamespace(), book)


def test_owner_or_read_only_uses_view_owner_field():
    user = UserFactory()
    order = OrderFactory(user=user)
    view = SimpleNamespace(owner_field="user")
    assert IsOwnerOrReadOnly().has_object_permission(req("PATCH", user), view, order)
    assert not IsOwnerOrReadOnly().has_object_permission(req("PATCH", UserFactory()), view, order)


@pytest.mark.parametrize("user_factory, method, expected", [
    (lambda: AnonymousUser(), "GET", True),
    (lambda: AnonymousUser(), "POST", False),
    (lambda: UserFactory(), "GET", True),
    (lambda: UserFactory(), "POST", False),
    (lambda: SuperuserFactory(), "POST", True),
    (lambda: SuperuserFactory(), "DELETE", True),
])
def test_admin_or_read_only(user_factory, method, expected):
    assert IsAdminOrReadOnly().has_permission(req(method, user_factory()), None) is expected
