"""Request logging: method, path, user, status, duration and correlation id."""

from __future__ import annotations

import logging
import time
import uuid

logger = logging.getLogger(__name__)
SKIP_PATHS = frozenset({"/health/"})
REQUEST_ID_HEADER = "HTTP_X_REQUEST_ID"


class RequestLoggingMiddleware:
    """Logs each request and propagates ``X-Request-ID`` (links ProjectA and ProjectB logs)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = request.META.get(REQUEST_ID_HEADER) or uuid.uuid4().hex[:12]
        request.request_id = request_id
        started = time.monotonic()
        response = self.get_response(request)
        response["X-Request-ID"] = request_id
        if request.path not in SKIP_PATHS:
            user = getattr(request, "user", None)
            name = user.get_username() if user is not None and user.is_authenticated else "anonymous"
            logger.info(
                "%s %s -> %s user=%s %.0fms rid=%s",
                request.method, request.path, response.status_code, name,
                (time.monotonic() - started) * 1000, request_id,
            )
        return response
