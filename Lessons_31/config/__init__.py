"""Initialize Celery whenever Django starts, including web and management commands."""

from .celery import app as celery_app

__all__ = ("celery_app",)
