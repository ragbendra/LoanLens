#!/bin/sh
set -e
python manage.py migrate --noinput
celery -A config worker -B --concurrency=1 --loglevel=info --schedule=/tmp/celerybeat-schedule &
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers 1 --timeout 60