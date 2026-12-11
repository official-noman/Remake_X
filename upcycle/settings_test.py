"""Django test settings — inherits from settings.py, overrides for tests."""

from __future__ import annotations

import os

# settings.py refuses to import without SECRET_KEY when DEBUG is False, so
# provide test-only values before importing it. Real env values win here and
# are overridden again below, so tests never depend on a developer's .env.
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-not-for-production")
os.environ.setdefault("DEBUG", "False")

from upcycle.settings import *  # noqa: E402, F401, F403

DEBUG = False
SECRET_KEY = "test-only-secret-key-not-for-production"
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
CSRF_TRUSTED_ORIGINS = ["http://testserver"]

# Plain-HTTP test client: no SSL redirect / secure-cookie / HSTS enforcement.
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SECURE_HSTS_SECONDS = 0

# ── Fast in-memory database ─────────────────────────────────────────────────
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

# ── No external services ────────────────────────────────────────────────────
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer",
    }
}

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "test@example.com"

# Dummy third-party credentials (never real keys).
STRIPE_PUBLIC_KEY = "pk_test_dummy"
STRIPE_SECRET_KEY = "sk_test_dummy"
STRIPE_WEBHOOK_SECRET = "whsec_test_dummy"
GROQ_API_KEY = "test-groq-key"
DESIGNER_WHATSAPP_NUMBER = "8801000000000"

ODOO_URL = "http://mock-odoo.local"
ODOO_DB = "mock_db"
ODOO_USERNAME = "admin"
ODOO_PASSWORD = "mock_password"

# AUTH_PASSWORD_VALIDATORS are inherited from settings.py on purpose:
# registration tests must use a strong password, as in production.

# Fast password hashing for tests only.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

# ── Silence noisy logging ───────────────────────────────────────────────────
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
