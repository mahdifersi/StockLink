#!/bin/sh
# web: applies pending migrations (never resets anything) then starts gunicorn.
# scheduler: periodic jobs. Anything else is executed as-is (e.g. "python manage.py seed_demo").
set -e
case "$1" in
  web)
    python manage.py migrate --noinput
    python manage.py collectstatic --noinput >/dev/null
    exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 \
      --workers "${GUNICORN_WORKERS:-3}" --timeout 60 --access-logfile - --forwarded-allow-ips="*"
    ;;
  scheduler)
    exec python manage.py run_scheduler --interval "${SCHEDULER_INTERVAL:-30}"
    ;;
  *)
    exec "$@"
    ;;
esac
