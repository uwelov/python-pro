"""config.settings.production must refuse unsafe configuration (checked in a clean subprocess)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GOOD = {"SECRET_KEY": "x" * 60, "ALLOWED_HOSTS": "warehouse.example.com", "REDIS_URL": "redis://r:6379/4",
        "DB_ENGINE": "postgres", "DJANGO_SETTINGS_MODULE": "config.settings.production"}


def load(**overrides):
    env = {k: v for k, v in os.environ.items() if k not in GOOD and k not in ("DATABASE_URL",)}
    env.update(GOOD)
    env.update(overrides)
    code = "import django; from django.conf import settings; print(settings.DEBUG, settings.SECURE_CONTENT_TYPE_NOSNIFF)"
    return subprocess.run([sys.executable, "-c", f"{code}; django.setup()"], cwd=ROOT, env=env, capture_output=True, text=True)


def test_valid_production_config_loads():
    result = load()
    assert result.returncode == 0 and result.stdout.strip() == "False True"


@pytest.mark.parametrize("override", [
    {"SECRET_KEY": "change-me-please"}, {"ALLOWED_HOSTS": "*"}, {"REDIS_URL": ""}, {"DB_ENGINE": "sqlite"},
])
def test_unsafe_production_config_is_rejected(override):
    result = load(**override)
    assert result.returncode != 0 and "ImproperlyConfigured" in result.stderr
