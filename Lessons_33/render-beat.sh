#!/bin/sh
set -eu
exec celery -A config beat --loglevel=info --schedule=/tmp/celerybeat-schedule
