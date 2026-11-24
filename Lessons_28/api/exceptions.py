"""Єдиний обробник помилок API."""

from __future__ import annotations

from django.utils.translation import gettext as _
from rest_framework.exceptions import Throttled
from rest_framework.views import exception_handler


def api_exception_handler(exc, context):
    """Стандартний обробник DRF + повністю перекладене повідомлення для 429.

    Вбудований текст DRF для `Throttled` у українській локалі змішує дві мови
    («Запит було проігноровано. Expected available in 57 seconds.»). Заголовок `Retry-After`
    лишається — за ним клієнти й так розуміють, скільки чекати.
    """
    response = exception_handler(exc, context)
    if response is not None and isinstance(exc, Throttled) and exc.wait is not None:
        response.data["detail"] = _("Забагато запитів. Повторіть спробу через %(wait)d с.") % {"wait": int(exc.wait) + 1}
    return response
