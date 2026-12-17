"""StockLink settings. All environment-specific values come from environment variables."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_int(name, default):
    return int(os.environ.get(name, default))


ENVIRONMENT = env("STOCKLINK_ENV", "development")  # development | test | production
DEBUG = env_bool("DJANGO_DEBUG", ENVIRONMENT == "development")
SECRET_KEY = env("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if ENVIRONMENT == "production":
        raise ImproperlyConfigured("DJANGO_SECRET_KEY is required in production")
    SECRET_KEY = "dev-only-insecure-key-not-for-production"
if ENVIRONMENT == "production" and DEBUG:
    raise ImproperlyConfigured("DEBUG must be disabled in production")

ALLOWED_HOSTS = [
    h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,backend").split(",") if h.strip()
]
CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in env("DJANGO_CSRF_TRUSTED_ORIGINS", "http://localhost:8080,http://localhost:5173").split(",")
    if o.strip()
]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "apps.common",
    "apps.accounts",
    "apps.organizations",
    "apps.audit",
    "apps.catalog",
    "apps.inventory",
    "apps.pricing",
    "apps.subscriptions",
    "apps.checkout",
    "apps.orders",
    "apps.messaging",
    "apps.reporting",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "apps.common.middleware.RequestIdMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.common.middleware.AdminSecondFactorMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.common.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB", "stocklink"),
        "USER": env("POSTGRES_USER", "postgres"),
        "PASSWORD": env("POSTGRES_PASSWORD", ""),
        "HOST": env("POSTGRES_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "55432"),
        "CONN_MAX_AGE": env_int("POSTGRES_CONN_MAX_AGE", 0),
        "OPTIONS": {"connect_timeout": env_int("POSTGRES_CONNECT_TIMEOUT", 3)},
        "TEST": {"NAME": env("POSTGRES_TEST_DB", "test_stocklink")},
    }
}

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "fr"
LANGUAGES = [("fr", "Français"), ("ar", "العربية")]
TIME_ZONE = "Africa/Tunis"
USE_TZ = True  # stored as UTC
USE_I18N = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_ROOT = Path(env("STOCKLINK_MEDIA_ROOT", str(BASE_DIR / "media")))
MEDIA_URL = "/media/"
# Private documents (justificatifs, incident attachments) never live under MEDIA_ROOT/public.
PRIVATE_MEDIA_ROOT = Path(env("STOCKLINK_PRIVATE_MEDIA_ROOT", str(BASE_DIR / "private_media")))
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = env_int("SESSION_COOKIE_AGE", 60 * 60 * 12)
CSRF_COOKIE_HTTPONLY = False  # the SPA reads it to send X-CSRFToken
CSRF_COOKIE_SAMESITE = "Lax"
SECURE = ENVIRONMENT == "production"
SESSION_COOKIE_SECURE = SECURE
CSRF_COOKIE_SECURE = SECURE
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", False) and SECURE
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if SECURE else None
SECURE_HSTS_SECONDS = 31536000 if SECURE else 0
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = env("EMAIL_HOST", "localhost")
EMAIL_PORT = env_int("EMAIL_PORT", 1025)
EMAIL_TIMEOUT = env_int("EMAIL_TIMEOUT", 5)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", False)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "StockLink <no-reply@stocklink.example.test>")
FRONTEND_URL = env("FRONTEND_URL", "http://localhost:8080")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.common.auth.CsrfEnforcedSessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend"],
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.StandardPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "apps.common.errors.exception_handler",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.MultiPartParser",
    ],
    "UNAUTHENTICATED_USER": "django.contrib.auth.models.AnonymousUser",
}
if DEBUG:
    REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"].append("rest_framework.renderers.BrowsableAPIRenderer")

SPECTACULAR_SETTINGS = {
    "TITLE": "StockLink API",
    "DESCRIPTION": "API B2B grossistes / détaillants. Montants en millimes entiers (*_millimes), horodatages ISO 8601 UTC.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": "/api/v1",
    "ENUM_NAME_OVERRIDES": {
        "OrganizationKindEnum": "apps.organizations.models.Organization.Kind",
        "PaymentEventKindEnum": "apps.orders.models.PaymentEvent.Kind",
        "IncidentKindEnum": "apps.orders.models.Incident.Kind",
        "LanguageEnum": [("fr", "fr"), ("ar", "ar")],
    },
}

# Business configuration (V1 defaults, overridable per environment)
STOCKLINK = {
    "ORDER_ACCEPT_HOURS": env_int("STOCKLINK_ORDER_ACCEPT_HOURS", 24),
    "QUOTE_TTL_MINUTES": env_int("STOCKLINK_QUOTE_TTL_MINUTES", 15),
    "IMPORT_MAX_ROWS": env_int("STOCKLINK_IMPORT_MAX_ROWS", 5000),
    "IMPORT_MAX_BYTES": env_int("STOCKLINK_IMPORT_MAX_BYTES", 5 * 1024 * 1024),
    "UPLOAD_MAX_BYTES": env_int("STOCKLINK_UPLOAD_MAX_BYTES", 5 * 1024 * 1024),
    "INVITATION_TTL_DAYS": env_int("STOCKLINK_INVITATION_TTL_DAYS", 7),
    "EMAIL_TOKEN_TTL_HOURS": env_int("STOCKLINK_EMAIL_TOKEN_TTL_HOURS", 48),
    "RESET_TOKEN_TTL_HOURS": env_int("STOCKLINK_RESET_TOKEN_TTL_HOURS", 2),
    "LOGIN_MAX_FAILURES": env_int("STOCKLINK_LOGIN_MAX_FAILURES", 5),
    "LOGIN_LOCK_MINUTES": env_int("STOCKLINK_LOGIN_LOCK_MINUTES", 15),
    "OUTBOX_MAX_ATTEMPTS": env_int("STOCKLINK_OUTBOX_MAX_ATTEMPTS", 5),
    "DEMO_ALLOWED": ENVIRONMENT != "production",
    # Platform administrators must confirm a TOTP code each session: forced in production, optional elsewhere.
    "ADMIN_2FA_REQUIRED": env_bool("STOCKLINK_ADMIN_2FA_REQUIRED", False) or ENVIRONMENT == "production",
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "apps.common.logging.JsonFormatter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
    "loggers": {"django.db.backends": {"level": "WARNING"}},
}
