import pytest
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.management import call_command
from rest_framework.test import APIClient

from accounts.permissions_config import MANAGERS, OPERATORS, SERVICES

from .factories import PASSWORD, StockItemFactory, UserFactory


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def password():
    return PASSWORD


@pytest.fixture
def groups(db):
    call_command("setup_groups", verbosity=0)


def _user_in(group_name, **extra):
    user = UserFactory(**extra)
    user.groups.add(Group.objects.get(name=group_name))
    return user


@pytest.fixture
def manager(groups):
    return _user_in(MANAGERS)


@pytest.fixture
def operator(groups):
    return _user_in(OPERATORS)


@pytest.fixture
def service(groups):
    return _user_in(SERVICES, is_service_account=True)


@pytest.fixture
def outsider(groups):
    return UserFactory()


@pytest.fixture
def item(db):
    return StockItemFactory(book_id=1, title="Dune", quantity_on_hand=10)


@pytest.fixture
def item2(db):
    return StockItemFactory(book_id=2, title="Kobzar", quantity_on_hand=3)


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def api_as(api):
    def _as(user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    return _as
