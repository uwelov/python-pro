#!/bin/sh
# Entry point of the web container: wait for DB, migrate, collectstatic, groups, service account.
set -e

if [ "${SKIP_BOOTSTRAP:-0}" = "1" ]; then
    exec "$@"
fi

if [ "$DB_ENGINE" = "postgres" ]; then
    echo "[entrypoint] waiting for PostgreSQL..."
    python - <<'PY'
import os, sys, time
import psycopg

params = dict(
    dbname=os.environ.get("POSTGRES_DB", ""), user=os.environ.get("POSTGRES_USER", ""),
    password=os.environ.get("POSTGRES_PASSWORD", ""), host=os.environ.get("POSTGRES_HOST", "localhost"),
    port=os.environ.get("POSTGRES_PORT", "5432"), connect_timeout=3,
)
for attempt in range(1, 31):
    try:
        psycopg.connect(**params).close()
        print(f"[entrypoint] PostgreSQL is up (attempt {attempt})")
        sys.exit(0)
    except psycopg.OperationalError as exc:
        print(f"[entrypoint] not ready ({attempt}/30): {exc}".splitlines()[0])
        time.sleep(2)
print("[entrypoint] PostgreSQL unreachable", file=sys.stderr)
sys.exit(1)
PY
fi

echo "[entrypoint] migrate"
python manage.py migrate --noinput
echo "[entrypoint] collectstatic"
python manage.py collectstatic --noinput --verbosity 0
python manage.py setup_groups

if [ -n "${BOOKSTORE_SERVICE_USER:-}" ] && [ -n "${BOOKSTORE_SERVICE_PASSWORD:-}" ]; then
    python manage.py create_service_account "$BOOKSTORE_SERVICE_USER" "$BOOKSTORE_SERVICE_PASSWORD"
fi
if [ -n "${DJANGO_SUPERUSER_USERNAME:-}" ] && [ -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
    python manage.py createsuperuser --noinput 2>/dev/null || echo "[entrypoint] superuser exists"
fi

echo "[entrypoint] starting: $*"
exec "$@"
