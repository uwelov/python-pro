"""HTTP client of ProjectA (B -> A). Used by the catalog sync task.

Error policy (the same contract is used by ProjectA's WarehouseClient):

* network errors, timeouts, HTTP 5xx / 429  -> ``BookstoreUnavailable`` (transient: Celery retries);
* other 4xx and malformed bodies           -> ``BookstoreError`` (permanent: do not retry, log + Sentry);
* a 401 with a cached JWT triggers exactly one re-login before giving up.
"""

from __future__ import annotations

import logging
import time
import uuid

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

TOKEN_CACHE_KEY = "bookstore-client:access-token"
TOKEN_SAFETY_MARGIN = 60  # seconds


class BookstoreError(Exception):
    """Permanent failure of a ProjectA call."""


class BookstoreUnavailable(BookstoreError):
    """Transient failure (network / 5xx / 429): safe to retry."""


class BookstoreClient:
    """Thin JWT client for ProjectA's public REST API."""

    def __init__(self, base_url: str | None = None, username: str | None = None, password: str | None = None,
                 timeout: tuple[float, float] | None = None, session: requests.Session | None = None):
        self.base_url = (base_url or settings.BOOKSTORE_API_URL).rstrip("/")
        self.username = username if username is not None else settings.BOOKSTORE_API_USER
        self.password = password if password is not None else settings.BOOKSTORE_API_PASSWORD
        self.timeout = timeout or settings.BOOKSTORE_TIMEOUT
        self.session = session or requests.Session()

    # ------------------------------------------------------------------ auth
    def _login(self) -> str:
        if not self.username:
            raise BookstoreError("BOOKSTORE_API_USER is not configured.")
        response = self._send("POST", "/api/auth/token/", json={"username": self.username, "password": self.password}, auth=False)
        token = response.get("access")
        if not token:
            raise BookstoreError("Token endpoint returned no access token.")
        cache.set(TOKEN_CACHE_KEY, token, timeout=25 * 60)
        return token

    def _token(self) -> str:
        return cache.get(TOKEN_CACHE_KEY) or self._login()

    # ------------------------------------------------------------- transport
    def _send(self, method: str, path: str, *, auth: bool = True, retry_auth: bool = True, **kwargs) -> dict:
        headers = {"X-Request-ID": uuid.uuid4().hex[:12], "Accept": "application/json"}
        if auth:
            headers["Authorization"] = f"Bearer {self._token()}"
        url = f"{self.base_url}{path}"
        started = time.monotonic()
        try:
            response = self.session.request(method, url, headers=headers, timeout=self.timeout, **kwargs)
        except (requests.ConnectionError, requests.Timeout) as exc:
            logger.warning("ProjectA %s %s failed: %s", method, path, exc.__class__.__name__)
            raise BookstoreUnavailable(f"{exc.__class__.__name__} calling ProjectA") from exc
        logger.info("ProjectA %s %s -> %s %.0fms rid=%s", method, path, response.status_code,
                    (time.monotonic() - started) * 1000, headers["X-Request-ID"])

        if response.status_code == 401 and auth and retry_auth:
            cache.delete(TOKEN_CACHE_KEY)
            return self._send(method, path, auth=auth, retry_auth=False, **kwargs)
        if response.status_code >= 500 or response.status_code == 429:
            raise BookstoreUnavailable(f"ProjectA answered {response.status_code}")
        if response.status_code >= 400:
            raise BookstoreError(f"ProjectA answered {response.status_code}: {response.text[:200]}")
        try:
            return response.json()
        except ValueError as exc:
            raise BookstoreError("ProjectA returned a non-JSON body") from exc

    # ------------------------------------------------------------------ API
    def iter_books(self, page_size: int = 100):
        """Yields every book of the catalog (follows ``next`` links, public endpoint)."""
        page = 1
        while True:
            data = self._send("GET", "/api/v1/books/", auth=False, params={"page": page, "page_size": page_size})
            yield from data.get("results", [])
            if not data.get("next"):
                return
            page += 1
