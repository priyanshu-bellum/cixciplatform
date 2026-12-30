"""
CIXCI Platform Django Settings
"""
from datetime import timedelta
from pathlib import Path
from decouple import config

BASE_DIR = Path(__file__).resolve().parent.parent

# Release gate: enable after canonical entity/vendor/fee/relationship setup is reviewed.
REGIONAL_VISIBILITY_ENFORCE = config("REGIONAL_VISIBILITY_ENFORCE", default=False, cast=bool)
VENDOR_CATALOG_ENCRYPTION_KEYS = [value.strip() for value in config("VENDOR_CATALOG_ENCRYPTION_KEYS", default="").split(",") if value.strip()]

# ─── Security ─────────────────────────────────────────────────────────────────
SECRET_KEY = config("SECRET_KEY", default="dev-secret-key-change-in-production")
DEBUG = config("DEBUG", default=True, cast=bool)
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="localhost,127.0.0.1").split(",")

# ─── Applications ─────────────────────────────────────────────────────────────
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "daphne",
    "channels",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "django_filters",
    "drf_spectacular",
    "django_celery_beat",
    "django_celery_results",
    "storages",
]

LOCAL_APPS = [
    # Phase 1 — Foundation
    "apps.tenant",       # Tenant & Company Model
    # Phase 2 — Catalog
    "apps.audit",        # Logs & Audit File Tracking
    "apps.notification", # Notification Platform Service
    "apps.media",        # Media & Image Asset Management
    "apps.devices",      # Device Catalog
    "apps.catalog",      # Product Catalog
    # Phase 3 — Commerce
    "apps.pricing",      # Pricing
    "apps.routing",      # Order Routing
    "apps.fulfillment",  # Fulfillment & Returns
    # Phase 4 — Finance
    "apps.invoicing",    # Invoice Management
    "apps.integration",  # Integration Management
    # Phase 5 — Intelligence
    "apps.analytics",    # Analytics & Reporting
    "apps.procurement",  # Procurement / Purchase Orders
    # Phase 6 — Launch
    "apps.launch",       # Launch & Event Management
    # Phase 7 — Marketing
    "apps.marketing",    # Marketing Studio (social posts)
]

INSTALLED_APPS = THIRD_PARTY_APPS + DJANGO_APPS + LOCAL_APPS

# ─── Middleware ────────────────────────────────────────────────────────────────
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.tenant.middleware.TenantIsolationMiddleware",
    "apps.integration.api_activity.ApiKeyRequestLogMiddleware",
    # After API Activity so API-key calls refused for maintenance are still recorded.
    "apps.tenant.maintenance.MaintenanceModeMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ─── Database ─────────────────────────────────────────────────────────────────
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config("DB_NAME", default="cixci"),
        "USER": config("DB_USER", default="cixci"),
        "PASSWORD": config("DB_PASSWORD", default="cixci"),
        "HOST": config("DB_HOST", default="localhost"),
        "PORT": config("DB_PORT", default="5432"),
        "CONN_MAX_AGE": int(config("CONN_MAX_AGE", default="600")),
        "CONN_HEALTH_CHECKS": True,
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ─── Custom Auth User ──────────────────────────────────────────────────────────
AUTH_USER_MODEL = "tenant.User"

# ─── Cache / Redis ────────────────────────────────────────────────────────────
REDIS_URL = config("REDIS_URL", default="redis://localhost:6379/0")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    }
}

# ─── Channels (WebSocket) ────────────────────────────────────────────────────
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [config("REDIS_URL", default="redis://localhost:6379/0")],
        },
    },
}

# ─── Celery ───────────────────────────────────────────────────────────────────
CELERY_BROKER_URL = config("CELERY_BROKER_URL", default="redis://localhost:6379/1")
CELERY_RESULT_BACKEND = "django-db"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = "UTC"
# API Activity keeps API-key request history for this many days.
API_REQUEST_LOG_RETENTION_DAYS = config("API_REQUEST_LOG_RETENTION_DAYS", default=90, cast=int)
CELERY_TASK_ALWAYS_EAGER = config("CELERY_TASK_ALWAYS_EAGER", default=True, cast=bool)

CELERY_BEAT_SCHEDULE = {
    "purge_api_request_logs_daily": {
        "task": "integration.api_activity.purge", "schedule": 86400.0,
    },
    "send_buyer_agreement_expiry_notices_daily": {
        "task": "apps.pricing.tasks.send_buyer_agreement_expiry_notices", "schedule": 86400.0,
    },
    "dispatch_vendor_catalog_syncs": {
        "task": "integration.vendor_catalog.dispatch", "schedule": 60.0,
        "options": {"queue": "vendor_catalog"},
    },
    "retry_missing_vendor_images_hourly": {
        "task": "integration.vendor_catalog.retry_images", "schedule": 3600.0,
        "options": {"queue": "vendor_catalog"},
    },
    "evaluate_vendor_slas_every_15_mins": {
        "task": "apps.fulfillment.tasks.evaluate_vendor_slas",
        "schedule": 900.0,
    },
    "dispatch_buyer_signals_every_5_mins": {
        "task": "apps.fulfillment.tasks.dispatch_buyer_signals",
        "schedule": 300.0,
    },
    "run_manual_vendor_exports_every_15_mins": {
        "task": "apps.routing.tasks.run_manual_vendor_exports",
        "schedule": 900.0,
    },
    "update_device_lifecycle_statuses_hourly": {
        "task": "apps.devices.tasks.update_device_lifecycle_statuses",
        "schedule": 3600.0,
    },
    "update_product_statuses_by_date_hourly": {
        "task": "apps.catalog.tasks.update_product_statuses_by_date",
        "schedule": 3600.0,
    },
    "poll_carrier_tracking_every_30_mins": {
        "task": "apps.fulfillment.tasks.poll_carrier_tracking",
        "schedule": 1800.0,
    },
    "dispatch_due_shipment_polls_every_5_mins": {
        "task": "integration.vendor_commerce.dispatch_polls",
        "schedule": 300.0,
        "options": {"queue": "vendor_commerce"},
    },
    "retry_stalled_outbound_webhooks_every_2_mins": {
        "task": "integration.vendor_commerce.retry_outbound",
        "schedule": 120.0,
        "options": {"queue": "vendor_commerce"},
    },
    "retry_buyer_webhooks_every_2_mins": {
        "task": "integration.buyer_webhooks.retry",
        "schedule": 120.0,
        "options": {"queue": "vendor_commerce"},
    },
    "publish_due_marketing_posts_every_minute": {
        "task": "marketing.publish_due", "schedule": 60.0,
    },
    "dispatch_finance_syncs_every_hour": {
        "task": "integration.vendor_commerce.dispatch_finance_syncs",
        "schedule": 3600.0,
        "options": {"queue": "vendor_commerce"},
    },
}

# ─── Marketing Studio ─────────────────────────────────────────────────────────
# Caption drafting model: "groq", "openai" or "anthropic". No key: fact-based templates only.
MARKETING_LLM_PROVIDER = config("MARKETING_LLM_PROVIDER", default="groq")
MARKETING_LLM_API_KEY = config("MARKETING_LLM_API_KEY", default="")
MARKETING_LLM_MODEL = config("MARKETING_LLM_MODEL", default="")
MARKETING_LLM_BASE_URL = config("MARKETING_LLM_BASE_URL", default="")
# Social publishing (Ayrshare primary API key). Empty: posts can be made and approved, not sent.
AYRSHARE_API_KEY = config("AYRSHARE_API_KEY", default="")

# ─── REST Framework ───────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    # Order matters: DRF answers an unauthenticated or expired-token request with
    # 401 only when the FIRST class declares a WWW-Authenticate header. Session
    # authentication declares none, so it must not come first; with it first every
    # such request became 403 and the frontend's refresh-on-401 never ran.
    "DEFAULT_AUTHENTICATION_CLASSES": [
        # Company API keys may arrive in the Authorization header, so they are
        # recognised before JWT would reject them as a malformed token.
        "apps.integration.authentication.CompanyAPIKeyAuthentication",
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "100/hour",           # Unauthenticated users: 100 requests/hour
        "user": "1000/hour",          # Authenticated users: 1000 requests/hour
        "vendor": "2000/hour",        # Vendors (bulk operations): 2000 requests/hour
        "buyer": "1500/hour",         # Buyers: 1500 requests/hour
        "admin": "5000/hour",         # Admins: 5000 requests/hour
        "csv_import": "10/hour",      # CSV imports: 10/hour (heavy operations)
        "export": "20/hour",          # Exports: 20/hour
        "webhook": "100/minute",      # Webhooks: 100/minute
        "login_code": "30/hour",      # Email sign-in codes requested/entered per IP (TASK-097)
        "passkey_login": "120/hour",  # Passkey sign-in attempts per IP (TASK-097)
    },
    "DEFAULT_PAGINATION_CLASS": "config.pagination.CixciCursorPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "config.exceptions.cixci_exception_handler",
}

# ─── JWT ──────────────────────────────────────────────────────────────────────
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=config("JWT_ACCESS_TOKEN_LIFETIME_MINUTES", default=60, cast=int)
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(
        days=config("JWT_REFRESH_TOKEN_LIFETIME_DAYS", default=14, cast=int)
    ),
    "ROTATE_REFRESH_TOKENS": False,
    "BLACKLIST_AFTER_ROTATION": False,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}

# ─── CORS ─────────────────────────────────────────────────────────────────────
FRONTEND_URL = config("FRONTEND_URL", default="http://localhost:5173")
CORS_ALLOWED_ORIGINS = [FRONTEND_URL]
# Passkeys belong to this domain. Empty: cixci.com for any *.cixci.com FRONTEND_URL (one passkey for
# test and live), else the FRONTEND_URL host (apps/tenant/login_methods.py).
WEBAUTHN_RP_ID = config("WEBAUTHN_RP_ID", default="")
CORS_ALLOW_CREDENTIALS = True

from corsheaders.defaults import default_headers
CORS_ALLOW_HEADERS = list(default_headers) + [
    "x-api-key",
    "x-cixci-entity",
]

# ─── OpenAPI / Spectacular ────────────────────────────────────────────────────
SPECTACULAR_SETTINGS = {
    "TITLE": "CIXCI Platform API",
    "DESCRIPTION": "CIXCI B2B Accessory Commerce Platform",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    # Pin CDN versions — redoc@latest (v2.2+) uses ES-module import.meta syntax
    # which crashes in a regular <script> tag and renders a blank page.
    "REDOC_DIST": "https://cdn.jsdelivr.net/npm/redoc@2.1.5",
    "SWAGGER_UI_DIST": "https://cdn.jsdelivr.net/npm/swagger-ui-dist@5.17.14",
    # Enable session authentication for schema fetching in Swagger UI
    "SWAGGER_UI_SETTINGS": {
        "withCredentials": True,
        "persistAuthorization": True,
    },
}

# ─── Static & Media Files ─────────────────────────────────────────────────────
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

USE_GCS = config("USE_GCS", default=False, cast=bool)
USE_S3 = config("USE_S3", default=False, cast=bool)
MEDIA_USE_SHORT_URLS = config("MEDIA_USE_SHORT_URLS", default=False, cast=bool)
MEDIA_BASE_URL = config("MEDIA_BASE_URL", default="")

if USE_GCS:
    DEFAULT_FILE_STORAGE = "storages.backends.gcloud.GoogleCloudStorage"
    GS_BUCKET_NAME = config("GS_BUCKET_NAME")
    GS_PROJECT_ID = config("GS_PROJECT_ID", default=None)
    _gs_creds = config("GS_CREDENTIALS", default="")
    GS_CREDENTIALS = _gs_creds if _gs_creds else None
    GS_FILE_OVERWRITE = False
    MEDIA_URL = f"https://storage.googleapis.com/{GS_BUCKET_NAME}/"
elif USE_S3:
    DEFAULT_FILE_STORAGE = "storages.backends.s3boto3.S3Boto3Storage"
    AWS_ACCESS_KEY_ID = config("AWS_ACCESS_KEY_ID")
    AWS_SECRET_ACCESS_KEY = config("AWS_SECRET_ACCESS_KEY")
    AWS_STORAGE_BUCKET_NAME = config("AWS_STORAGE_BUCKET_NAME")
    AWS_S3_REGION_NAME = config("AWS_S3_REGION_NAME", default="us-east-1")
    AWS_S3_ENDPOINT_URL = config("AWS_S3_ENDPOINT_URL", default=None)
    AWS_DEFAULT_ACL = None
    AWS_S3_FILE_OVERWRITE = False
    MEDIA_URL = f"https://{AWS_STORAGE_BUCKET_NAME}.s3.amazonaws.com/"
else:
    MEDIA_URL = "/media/"
    MEDIA_ROOT = BASE_DIR / "media"

# Allow explicit MEDIA_URL override from environment (used when USE_S3/USE_GCS
# env vars are not passed to the container but the proxy still needs the real
# storage base URL for redirects).
_media_url_override = config("MEDIA_URL", default="")
if _media_url_override:
    MEDIA_URL = _media_url_override

# ─── Media / Image Asset Validation limits (Rule §4-§6) ───────────────────────
MEDIA_IMAGE_MAX_SIZE = config("MEDIA_IMAGE_MAX_SIZE", default=10 * 1024 * 1024, cast=int)
MEDIA_IMAGE_MIN_BYTES = config("MEDIA_IMAGE_MIN_BYTES", default=100, cast=int)
MEDIA_ZIP_MAX_SIZE = config("MEDIA_ZIP_MAX_SIZE", default=100 * 1024 * 1024, cast=int)
MEDIA_ZIP_MAX_UNCOMPRESSED_SIZE = config(
    "MEDIA_ZIP_MAX_UNCOMPRESSED_SIZE", default=500 * 1024 * 1024, cast=int
)
MEDIA_IMAGE_MAX_DIMENSION = config("MEDIA_IMAGE_MAX_DIMENSION", default=8000, cast=int)
MEDIA_IMAGE_MIN_DIMENSION = config("MEDIA_IMAGE_MIN_DIMENSION", default=100, cast=int)
# Enforce the media-readiness rule on buyer-facing catalog queries (Rule §24).
MEDIA_READINESS_ENFORCE_BUYER = config("MEDIA_READINESS_ENFORCE_BUYER", default=True, cast=bool)
# Validate product-import image URLs (format/reachability/PNG) (Rule §11/§22).
MEDIA_VALIDATE_IMPORT_URLS = config("MEDIA_VALIDATE_IMPORT_URLS", default=True, cast=bool)

# ─── Email ────────────────────────────────────────────────────────────────────
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default="noreply@cixci.com")
RESEND_API_KEY = config("RESEND_API_KEY", default="").strip()
SENDGRID_API_KEY = config("SENDGRID_API_KEY", default="").strip()

if RESEND_API_KEY:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = "smtp.resend.com"
    EMAIL_PORT = 465
    EMAIL_USE_SSL = True
    EMAIL_HOST_USER = "resend"
    EMAIL_HOST_PASSWORD = RESEND_API_KEY
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# ─── Internationalisation ─────────────────────────────────────────────────────
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# ─── Logging ──────────────────────────────────────────────────────────────────
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "[{asctime}] {levelname} {name} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
    "loggers": {
        "django": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "apps": {"handlers": ["console"], "level": "DEBUG", "propagate": False},
    },
}

# ─── Error reporting (self-hosted GlitchTip, errors.cixci.com) ───────────────
# Off unless GLITCHTIP_DSN is set. Test and live report to the same GlitchTip project
# and are told apart by GLITCHTIP_ENVIRONMENT. What is sent: config/error_reporting.py.
GLITCHTIP_DSN = config("GLITCHTIP_DSN", default="")
GLITCHTIP_ENVIRONMENT = config("GLITCHTIP_ENVIRONMENT", default="")
import sys as _sys
if GLITCHTIP_DSN and "pytest" not in _sys.modules:
    from config.error_reporting import init_error_reporting
    init_error_reporting(GLITCHTIP_DSN, GLITCHTIP_ENVIRONMENT, config("GLITCHTIP_RELEASE", default=""),
                         config("GLITCHTIP_TRACES_SAMPLE_RATE", default="0"))

SESSION_COOKIE_NAME = "cixci_sessionid"
SESSION_COOKIE_PATH = "/"  # Cookie available for all paths
SESSION_COOKIE_DOMAIN = None  # Use default domain (same domain that set it)
SESSION_COOKIE_SAMESITE = "Lax"  # Allow cookies to be sent on same-site requests
SESSION_COOKIE_HTTPONLY = True  # Prevent JavaScript access (security)
SESSION_COOKIE_SECURE = not DEBUG  # HTTPS only in production
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = not DEBUG
# Allow CSRF for production domains
CSRF_TRUSTED_ORIGINS = config(
    "CSRF_TRUSTED_ORIGINS",
    default="https://testnew.cixci.com,https://livenew.cixci.com"
).split(",")

