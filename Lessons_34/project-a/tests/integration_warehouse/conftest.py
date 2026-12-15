"""Спільні фікстури інтеграції зі складом: ProjectB мокається бібліотекою `responses` (жодної мережі)."""

import pytest
import responses

WAREHOUSE = "http://warehouse.test"


@pytest.fixture(autouse=True)
def warehouse_settings(settings):
    settings.WAREHOUSE_ENABLED = True
    settings.WAREHOUSE_API_URL = WAREHOUSE
    settings.WAREHOUSE_API_USER = "bookstore"
    settings.WAREHOUSE_API_PASSWORD = "a-very-long-password"
    settings.WAREHOUSE_TIMEOUT = (1, 1)
    settings.WAREHOUSE_SYNC_MAX_RETRIES = 2


@pytest.fixture
def mock_warehouse():
    """Активний мок ProjectB з уже зареєстрованим ендпоінтом логіну."""
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.post(f"{WAREHOUSE}/api/auth/token/", json={"access": "tok", "refresh": "ref"})
        yield rsps


def calls(rsps, suffix):
    return [c for c in rsps.calls if c.request.url.endswith(suffix) or suffix in c.request.url]


@pytest.fixture
def eager_retries(monkeypatch):
    """У тестах EAGER_PROPAGATES=True пробрасує `Retry` назовні. Для перевірки повторів вмикаємо
    поведінку, близьку до воркера: Retry -> негайний повторний запуск задачі в тому ж процесі."""
    from config.celery import app

    previous = app.conf.task_eager_propagates
    app.conf.task_eager_propagates = False
    yield
    app.conf.task_eager_propagates = previous
