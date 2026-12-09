"""Cloud production configuration, hardened for HTTPS reverse proxies."""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403

DEBUG = False
if not env("SECRET_KEY", default="") or env("SECRET_KEY") == "change-me-to-a-long-random-string":
    raise ImproperlyConfigured("Set a strong SECRET_KEY before production deployment")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])
if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("Configure explicit ALLOWED_HOSTS in production")
if not env("DATABASE_URL", default="") and env("DB_ENGINE", default="sqlite") != "postgres":
    raise ImproperlyConfigured("Production requires DATABASE_URL or PostgreSQL settings")
if not env("REDIS_URL", default=""):
    raise ImproperlyConfigured("Production requires REDIS_URL")
if not env("CELERY_BROKER_URL", default=""):
    raise ImproperlyConfigured("Production requires CELERY_BROKER_URL")

CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=False)
SECURE_HSTS_PRELOAD = False
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"

# Cloud providers terminate TLS and provide X-Forwarded-Proto.
# Only use behind a trusted reverse proxy.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
STORAGES["staticfiles"]["BACKEND"] = "whitenoise.storage.CompressedManifestStaticFilesStorage"

# Keep logs on stdout; cloud container disks are ephemeral.
LOGGING["handlers"].pop("file_app", None)
LOGGING["handlers"].pop("file_requests", None)
for _logger in LOGGING["loggers"].values():
    _logger["handlers"] = ["console"]

# Reject silent console-only email in actual production if delivery is expected.
