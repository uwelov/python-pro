"""Production configuration (behind NGINX / HTTPS reverse proxy)."""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403

DEBUG = False
if not env("SECRET_KEY", default="") or env("SECRET_KEY").startswith("change-me"):  # noqa: F405
    raise ImproperlyConfigured("Set a strong SECRET_KEY before production deployment")
if "*" in ALLOWED_HOSTS:  # noqa: F405
    raise ImproperlyConfigured("Configure explicit ALLOWED_HOSTS in production")
if not env("REDIS_URL", default=""):  # noqa: F405
    raise ImproperlyConfigured("Production requires REDIS_URL")
if DB_ENGINE != "postgres" and not env("DATABASE_URL", default=""):  # noqa: F405
    raise ImproperlyConfigured("Production requires PostgreSQL (DB_ENGINE=postgres or DATABASE_URL)")

# TLS is terminated by the edge proxy. Set to True when the proxy forwards X-Forwarded-Proto=https.
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=False)  # noqa: F405
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=0)  # noqa: F405
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SESSION_COOKIE_SECURE = SECURE_SSL_REDIRECT
CSRF_COOKIE_SECURE = SECURE_SSL_REDIRECT
SESSION_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
