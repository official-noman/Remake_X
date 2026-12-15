import os
import environ
import dj_database_url
from celery.schedules import crontab
from pathlib import Path

# ── 1. INITIALIZE ENVIRONMENT VARIABLES ──────────────────────────────────────
# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
# Take environment variables from .env file
environ.Env.read_env(os.path.join(BASE_DIR, '.env'))

# ── 2. SECURITY WARNINGS ─────────────────────────────────────────────────────
# সিক্রেট কী এবং ডিবগ মোড .env থেকে নেবে, না পেলে ডিফল্টটা ব্যবহার করবে
DEBUG = env.bool('DEBUG', default=False)

SECRET_KEY = env('SECRET_KEY', default='')
if not SECRET_KEY:
    if not DEBUG:
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured('SECRET_KEY environment variable is required when DEBUG=False')
    SECRET_KEY = 'django-insecure-local-dev-only-key'

ALLOWED_HOSTS = env.list('ALLOWED_HOSTS', default=['localhost', '127.0.0.1'])
CSRF_TRUSTED_ORIGINS = env.list(
    'CSRF_TRUSTED_ORIGINS',
    default=['http://localhost:8000', 'http://127.0.0.1:8000', 'http://localhost:8080', 'http://127.0.0.1:8080'],
)

# Railway injects RAILWAY_PUBLIC_DOMAIN automatically — trust it without extra config
RAILWAY_PUBLIC_DOMAIN = env('RAILWAY_PUBLIC_DOMAIN', default='')
if RAILWAY_PUBLIC_DOMAIN:
    ALLOWED_HOSTS.append(RAILWAY_PUBLIC_DOMAIN)
    CSRF_TRUSTED_ORIGINS.append(f'https://{RAILWAY_PUBLIC_DOMAIN}')

# Render injects RENDER_EXTERNAL_HOSTNAME automatically
RENDER_EXTERNAL_HOSTNAME = env('RENDER_EXTERNAL_HOSTNAME', default='')
if RENDER_EXTERNAL_HOSTNAME:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
    CSRF_TRUSTED_ORIGINS.append(f'https://{RENDER_EXTERNAL_HOSTNAME}')

# Running behind a TLS-terminating proxy (Railway / Cloudflare)
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = env.bool('SECURE_SSL_REDIRECT', default=True)
    # Health check endpoint is hit over plain HTTP by the platform
    SECURE_REDIRECT_EXEMPT = [r'^healthz/?$']
    SECURE_CONTENT_TYPE_NOSNIFF = True
    # Opt-in HSTS once your domain is confirmed HTTPS-only (e.g. 31536000)
    SECURE_HSTS_SECONDS = env.int('SECURE_HSTS_SECONDS', default=0)

# ── 3. APPLICATION DEFINITION ────────────────────────────────────────────────
INSTALLED_APPS =[
    'daphne',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'channels',
    'rest_framework',
    'django_filters',
    'myapp',
    'odoo_sync.apps.OdooSyncConfig',
]

MIDDLEWARE =[
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware', # 🟢 Render-এ CSS পাওয়ার জন্য এটি মাস্ট!
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'upcycle.urls'

TEMPLATES =[
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS':[os.path.join(BASE_DIR, 'templates')],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors':[
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'myapp.context_processors.demo',
            ],
        },
    },
]

WSGI_APPLICATION = 'upcycle.wsgi.application'
ASGI_APPLICATION = 'upcycle.asgi.application'

# ── 4. DATABASE & AUTH ───────────────────────────────────────────────────────
DATABASES = {
    'default': dj_database_url.config(
        default=f"sqlite:///{os.path.join(BASE_DIR, 'db.sqlite3')}",
        conn_max_age=env.int('DB_CONN_MAX_AGE', default=60),
        conn_health_checks=True,
    )
}

AUTH_USER_MODEL = 'myapp.CustomUser'

AUTH_PASSWORD_VALIDATORS =[
    # ... (default validators can go here)
]

# ── 5. INTERNATIONALIZATION ──────────────────────────────────────────────────
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# ── 6. STATIC & MEDIA FILES (🟢 FIXED E002 ERROR) ────────────────────────────
STATIC_URL = '/static/'

# প্রোডাকশনে (Render-এ) জ্যাঙ্গো সব স্ট্যাটিক ফাইল এই 'staticfiles' ফোল্ডারে জমা করবে
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')

# আপনার নিজের তৈরি করা CSS/JS গুলো এই 'static' ফোল্ডারে থাকবে
STATICFILES_DIRS =[
    os.path.join(BASE_DIR, 'static'),
]

# WhiteNoise storage - স্ট্যাটিক ফাইল ফাস্ট লোড করার জন্য
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
}

MEDIA_URL = '/media/'
# On Railway, mount a volume and set MEDIA_ROOT to it (e.g. /data/media) so uploads survive redeploys
MEDIA_ROOT = env('MEDIA_ROOT', default=os.path.join(BASE_DIR, 'media'))
# Serve uploaded media from Django itself (no separate file server on free tiers)
SERVE_MEDIA = env.bool('SERVE_MEDIA', default=True)

# ── 7. OTHER SETTINGS ────────────────────────────────────────────────────────
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/home/'
LOGOUT_REDIRECT_URL = '/'

# ── 8. STRIPE & API KEYS ─────────────────────────────────────────────────────
STRIPE_PUBLIC_KEY = env('STRIPE_PUBLIC_KEY', default='')
STRIPE_SECRET_KEY = env('STRIPE_SECRET_KEY', default='')

# ── DEMO MODE ───────────────────────────────────────────────────────────────
# Seeds a demo catalog + Odoo sync history on startup, shows demo login
# details on the login page, and simulates Stripe/Odoo when they aren't set up.
DEMO_MODE = env.bool('DEMO_MODE', default=False)
DEMO_USER_EMAIL = env('DEMO_USER_EMAIL', default='demo@remakex.com')
DEMO_USER_PASSWORD = env('DEMO_USER_PASSWORD', default='demo1234')

# AI chat (Groq) - temporarily stopped. Set CHAT_ENABLED=True to turn it back on.
CHAT_ENABLED = env.bool('CHAT_ENABLED', default=False)
CHAT_DISABLED_MESSAGE = 'AI chat is temporarily stopped.'

# ── 9. ODOO XML-RPC SETTINGS ────────────────────────────────────────────────
ODOO_URL = env('ODOO_URL', default='')
ODOO_DB = env('ODOO_DB', default='')
ODOO_USERNAME = env('ODOO_USERNAME', default='')
ODOO_PASSWORD = env('ODOO_PASSWORD', default='')

# ── 10. CELERY BEAT SCHEDULE ────────────────────────────────────────────────
CELERY_BEAT_SCHEDULE = {
    'sync_odoo_delta': {
        'task': 'odoo_sync.tasks.sync_odoo_products_delta',
        'schedule': 30 * 60,
        'kwargs': {'triggered_by': 'celery-beat'},
    },
    'sync_odoo_full': {
        'task': 'odoo_sync.tasks.sync_odoo_products_full',
        'schedule': crontab(hour=3, minute=0),
        'kwargs': {'triggered_by': 'celery-beat'},
    },
}

# ── 11. DJANGO REST FRAMEWORK ───────────────────────────────────────────────
REST_FRAMEWORK = {
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
    ],
    'EXCEPTION_HANDLER': 'odoo_sync.exceptions.problem_detail_exception_handler',
}

# ── 12. DJANGO CHANNELS ─────────────────────────────────────────────────────
# Redis is optional: without REDIS_URL the app runs as a single process
# (in-memory channel layer, Celery tasks executed inline). Good for free tiers.
REDIS_URL = env('REDIS_URL', default='')

if REDIS_URL:
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels_redis.core.RedisChannelLayer',
            'CONFIG': {'hosts': [REDIS_URL]},
        },
    }
else:
    CHANNEL_LAYERS = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}

# ── CELERY BROKER ────────────────────────────────────────────────────────────
CELERY_BROKER_URL = REDIS_URL or 'memory://'
CELERY_RESULT_BACKEND = REDIS_URL or 'cache+memory://'
CELERY_TASK_ALWAYS_EAGER = env.bool('CELERY_TASK_ALWAYS_EAGER', default=not REDIS_URL)

# ── LOGGING (to stdout so the platform captures it) ─────────────────────────
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'root': {'handlers': ['console'], 'level': env('LOG_LEVEL', default='INFO')},
}
