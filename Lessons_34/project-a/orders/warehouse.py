"""HTTP-клієнт складу (ProjectB): A -> B.

Контракт помилок (той самий, що й у `BookstoreClient` у ProjectB):

* мережа, таймаут, HTTP 5xx / 429 -> `WarehouseUnavailable` (тимчасова: Celery повторить із backoff);
* 404 -> `WarehouseNotFound`; 400/409/422 -> `WarehouseRejected` (складу відмовили по суті — повтор
  не допоможе: нестача товару, невідома книга, неправильний стан);
* 401 -> один повторний логін (токен міг спливти або бути відкликаним), далі — `WarehouseError`.

Кожен виклик логується (метод, шлях, статус, мс) і несе `X-Request-ID`, щоб зв'язати логи A і B.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Iterable
from typing import Any

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

TOKEN_CACHE_KEY = "warehouse-client:access-token"
TOKEN_CACHE_SECONDS = 25 * 60  # коротше за JWT_ACCESS_MINUTES (30 хв) за замовчуванням


class WarehouseError(Exception):
    """Базова помилка інтеграції зі складом."""

    def __init__(self, message: str, *, status_code: int | None = None, payload: dict | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload or {}

    @property
    def code(self) -> str:
        return str(self.payload.get("code", ""))


class WarehouseUnavailable(WarehouseError):
    """Склад тимчасово недоступний (мережа / 5xx / 429): можна повторити."""


class WarehouseNotFound(WarehouseError):
    """404: резервації/ресурсу немає."""


class WarehouseRejected(WarehouseError):
    """400/409/422: склад відмовив по суті, повторювати марно."""


class WarehouseClient:
    """Тонкий JWT-клієнт REST API складу."""

    def __init__(self, base_url: str | None = None, username: str | None = None, password: str | None = None,
                 timeout: tuple[float, float] | None = None, session: requests.Session | None = None) -> None:
        self.base_url = (base_url or settings.WAREHOUSE_API_URL).rstrip("/")
        self.username = settings.WAREHOUSE_API_USER if username is None else username
        self.password = settings.WAREHOUSE_API_PASSWORD if password is None else password
        self.timeout = timeout or settings.WAREHOUSE_TIMEOUT
        self.session = session or requests.Session()

    # ------------------------------------------------------------- автентифікація
    def _login(self) -> str:
        if not self.username:
            raise WarehouseError("WAREHOUSE_API_USER не налаштовано")
        data = self._request("POST", "/api/auth/token/", auth=False, json={"username": self.username, "password": self.password})
        token = data.get("access")
        if not token:
            raise WarehouseError("Склад не повернув access-токен")
        cache.set(TOKEN_CACHE_KEY, token, timeout=TOKEN_CACHE_SECONDS)
        return token

    def _token(self) -> str:
        return cache.get(TOKEN_CACHE_KEY) or self._login()

    # ------------------------------------------------------------------ транспорт
    def _request(self, method: str, path: str, *, auth: bool = True, retry_auth: bool = True, **kwargs: Any) -> Any:
        request_id = uuid.uuid4().hex[:12]
        headers = {"X-Request-ID": request_id, "Accept": "application/json"}
        if auth:
            headers["Authorization"] = f"Bearer {self._token()}"
        started = time.monotonic()
        try:
            response = self.session.request(method, f"{self.base_url}{path}", headers=headers, timeout=self.timeout, **kwargs)
        except (requests.ConnectionError, requests.Timeout) as exc:
            logger.warning("Склад %s %s: %s rid=%s", method, path, exc.__class__.__name__, request_id)
            raise WarehouseUnavailable(f"{exc.__class__.__name__} при зверненні до складу") from exc
        logger.info("Склад %s %s -> %s %.0fms rid=%s", method, path, response.status_code,
                    (time.monotonic() - started) * 1000, request_id)

        status = response.status_code
        if status == 401 and auth and retry_auth:
            cache.delete(TOKEN_CACHE_KEY)
            return self._request(method, path, auth=auth, retry_auth=False, **kwargs)
        payload = self._json(response)
        if status >= 500 or status == 429:
            raise WarehouseUnavailable(f"Склад відповів {status}", status_code=status, payload=payload)
        if status == 404:
            raise WarehouseNotFound("Не знайдено на складі", status_code=status, payload=payload)
        if status in (400, 409, 422):
            raise WarehouseRejected(str(payload.get("detail", f"Склад відмовив ({status})")), status_code=status, payload=payload)
        if status >= 400:
            raise WarehouseError(f"Склад відповів {status}", status_code=status, payload=payload)
        if payload is None:
            raise WarehouseError("Склад повернув не-JSON відповідь", status_code=status)
        return payload

    @staticmethod
    def _json(response: requests.Response) -> Any:
        try:
            return response.json()
        except ValueError:
            return {} if response.status_code >= 400 else None

    # --------------------------------------------------------------------- API
    def reserve(self, order_id: int, lines: Iterable[tuple[int, int]]) -> dict:
        """Резервує книги під замовлення (ідемпотентно за order_id)."""
        body = {"order_id": order_id, "lines": [{"book_id": b, "quantity": q} for b, q in lines]}
        return self._request("POST", "/api/v1/reservations/", json=body)

    def commit(self, order_id: int) -> dict:
        """Замовлення оплачено: товар залишає склад."""
        return self._request("POST", f"/api/v1/reservations/{order_id}/commit/")

    def release(self, order_id: int) -> dict:
        """Замовлення скасовано: резерв знімається."""
        return self._request("POST", f"/api/v1/reservations/{order_id}/release/")

    def availability(self, book_ids: Iterable[int]) -> dict[int, dict]:
        """Залишки для кількох книг одним запитом -> {book_id: {...}}."""
        ids = ",".join(str(i) for i in book_ids)
        rows = self._request("GET", "/api/v1/stock/availability/", params={"book_ids": ids})
        return {row["book_id"]: row for row in rows}
