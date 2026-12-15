#!/bin/sh
# Production entrypoint for Railway / any container host.
set -e

# Make sure the (possibly volume-mounted) media dir exists
mkdir -p "${MEDIA_ROOT:-/app/media}" 2>/dev/null || true

echo "Applying database migrations..."
python manage.py migrate --no-input

# Demo catalog, demo login and Odoo sync history (idempotent)
case "$DEMO_MODE" in
  [Tt]rue|1|yes) python manage.py seed_demo ;;
esac

# Optional one-time superuser creation (login is by email).
# Django reads DJANGO_SUPERUSER_EMAIL / _USERNAME / _PASSWORD from the env.
if [ -n "$DJANGO_SUPERUSER_EMAIL" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
  export DJANGO_SUPERUSER_USERNAME="${DJANGO_SUPERUSER_USERNAME:-admin}"
  python manage.py createsuperuser --no-input 2>/dev/null     || echo "Superuser already exists, skipping."
fi

echo "Starting Daphne on port ${PORT:-8000}..."
exec daphne -b 0.0.0.0 -p "${PORT:-8000}" --proxy-headers upcycle.asgi:application
