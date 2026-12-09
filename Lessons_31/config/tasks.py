"""Фонові системні операції Django."""

from celery import shared_task
from django.core.management import call_command


@shared_task(name="config.cleanup_expired_sessions")
def cleanup_expired_sessions() -> str:
    """Видаляє прострочені сесії з БД (SESSION_ENGINE=cached_db)."""
    call_command("clearsessions")
    return "expired sessions removed"
