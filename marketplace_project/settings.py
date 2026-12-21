"""
Налаштування Django-проєкту Marketplace (Етапи 1, 3, 4, 5, 6, 7).
Конфігурація винесена у змінні оточення (.env) за принципами 12-factor.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DJANGO_ENV = os.getenv("DJANGO_ENV", "development")
DEBUG = os.getenv("DJANGO_DEBUG", "True").lower() in ("1", "true", "yes")

# Секрети не зберігаються у коді (Етап 4 і 7). У dev-режимі використовується fallback лише для локального запуску.
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DJANGO_ENV == "production":
        raise RuntimeError("DJANGO_SECRET_KEY must be set in production!")
    SECRET_KEY = "dev-only-insecure-secret-key-replace-via-env"

ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Сторонні бібліотеки
    "rest_framework",
    "drf_spectacular",
    "corsheaders",
    # Навчальний застосунок
    "marketplace",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "marketplace_project.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "marketplace" / "templates"],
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

WSGI_APPLICATION = "marketplace_project.wsgi.application"

# Підключення до БД (Етап 1): SQLite за замовчуванням для запуску "з нуля"
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'db.sqlite3'}")
if DATABASE_URL.startswith("sqlite:///"):
    db_name = DATABASE_URL.replace("sqlite:///", "", 1)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": db_name if os.path.isabs(db_name) else str(BASE_DIR / db_name),
        }
    }
else:
    # Простий парсинг PostgreSQL URL виду postgres://user:pass@host:port/dbname
    from urllib.parse import urlparse

    parsed = urlparse(DATABASE_URL)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": parsed.path.lstrip("/"),
            "USER": parsed.username or "",
            "PASSWORD": parsed.password or "",
            "HOST": parsed.hostname or "localhost",
            "PORT": str(parsed.port or 5432),
        }
    }

# Кешування результатів зовнішніх запитів (Етап 4)
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "marketplace-cache",
    }
}

# Файлове сховище зображень товарів (Етап 3)
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
MAX_UPLOAD_IMAGE_MB = int(os.getenv("MAX_UPLOAD_IMAGE_MB", "5"))
MAX_UPLOAD_IMAGE_BYTES = MAX_UPLOAD_IMAGE_MB * 1024 * 1024

# Обмеження розміру тіла HTTP-запиту (Етап 7)
DATA_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "marketplace" / "static"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LANGUAGE_CODE = "uk"
TIME_ZONE = "Europe/Kyiv"
USE_I18N = True
USE_TZ = True

# JWT конфігурація (Етап 5)
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY") or SECRET_KEY
JWT_ALGORITHM = "HS256"
JWT_ACCESS_TTL_MINUTES = int(os.getenv("JWT_ACCESS_TTL_MINUTES", "15"))
JWT_REFRESH_TTL_DAYS = int(os.getenv("JWT_REFRESH_TTL_DAYS", "7"))

# Зовнішні інтеграції (Етап 4 і 7)
GEOCODING_API_URL = os.getenv("GEOCODING_API_URL", "https://nominatim.openstreetmap.org/search")
GEOCODING_TIMEOUT_SECONDS = float(os.getenv("GEOCODING_TIMEOUT_SECONDS", "3.0"))
GEOCODING_USER_AGENT = os.getenv("GEOCODING_USER_AGENT", "StudentMarketplaceApp/1.0")

MODERATION_API_URL = os.getenv("MODERATION_API_URL", "")
MODERATION_API_KEY = os.getenv("MODERATION_API_KEY", "")

OAUTH_CLIENT_ID = os.getenv("OAUTH_CLIENT_ID", "")
OAUTH_CLIENT_SECRET = os.getenv("OAUTH_CLIENT_SECRET", "")
OAUTH_REDIRECT_URI = os.getenv(
    "OAUTH_REDIRECT_URI", "http://127.0.0.1:8000/api/auth/oauth/google/callback"
)

# Початкові облікові записи для локальної демонстрації. Значення задаються тільки через .env.
DEMO_ADMIN_EMAIL = os.getenv("DEMO_ADMIN_EMAIL", "")
DEMO_ADMIN_PASSWORD = os.getenv("DEMO_ADMIN_PASSWORD", "")
DEMO_SELLER_EMAIL = os.getenv("DEMO_SELLER_EMAIL", "")
DEMO_SELLER_PASSWORD = os.getenv("DEMO_SELLER_PASSWORD", "")
DEMO_BUYER_EMAIL = os.getenv("DEMO_BUYER_EMAIL", "")
DEMO_BUYER_PASSWORD = os.getenv("DEMO_BUYER_PASSWORD", "")

# CORS та безпека (Етап 6)
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:8000"
    ).split(",")
    if origin.strip()
]
CORS_ALLOW_CREDENTIALS = False  # Використовуємо Authorization: Bearer JWT

if DJANGO_ENV == "production":
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_CONTENT_TYPE_NOSNIFF = True

# Django REST Framework + RFC 7807 + OpenAPI (Етапи 2, 3, 5)
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "marketplace.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.AllowAny",
    ],
    "EXCEPTION_HANDLER": "marketplace.exceptions.problem_details_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Marketplace API (Kramnytsia)",
    "DESCRIPTION": (
        "REST API платформи оголошень (варіант 3.3). Підтримує категорії, оголошення, "
        "обране, чат покупця і продавця, JWT-автентифікацію, RBAC, завантаження фото, "
        "фонову ШІ-модерацію та геокодування."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}
