"""Django settings. Everything environment-specific comes from env vars."""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

try:  # optional: load .env for local development
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR.parent / ".env")
    load_dotenv(BASE_DIR / ".env")
except ImportError:  # pragma: no cover
    pass


def env_list(name: str, default: str) -> list:
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


def parse_debug(value):
    """Debug mode is opt-in: only DJANGO_DEBUG=1 enables it."""
    return value == "1"


def resolve_secret_key(secret, debug):
    """A real secret key is mandatory unless debug mode is explicitly on (local development)."""
    if secret:
        return secret
    if debug:
        return "dev-insecure-key"
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY is not set. For local development put DJANGO_DEBUG=1 and a "
        "DJANGO_SECRET_KEY in your .env file (copy .env.example).")


DEBUG = parse_debug(os.environ.get("DJANGO_DEBUG"))
SECRET_KEY = resolve_secret_key(os.environ.get("DJANGO_SECRET_KEY", ""), DEBUG)

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1")
if os.environ.get("RENDER_EXTERNAL_HOSTNAME"):          # set automatically by Render
    ALLOWED_HOSTS.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])

if not DEBUG:  # behind a TLS-terminating proxy (Render, Railway, ...)
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

INSTALLED_APPS = [
    "django.contrib.contenttypes",   # required by DRF internals (no models of our own)
    "django.contrib.auth",
    "corsheaders",
    "rest_framework",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.gzip.GZipMiddleware",      # route geometry compresses ~6-8x
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3",
                         "NAME": BASE_DIR / "db.sqlite3"}}  # unused: the app is stateless

USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CORS_ALLOWED_ORIGINS = env_list("CORS_ORIGINS", "http://localhost:5173")

# Weather cache. Use Redis when REDIS_URL is set, otherwise per-process memory.
if os.environ.get("REDIS_URL"):
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache",
                          "LOCATION": os.environ["REDIS_URL"],
                          # fail fast if Redis is down, instead of hanging every request
                          "OPTIONS": {"socket_connect_timeout": 1, "socket_timeout": 1}}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "DEFAULT_THROTTLE_CLASSES": ["apps.api.throttling.ResilientAnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": os.environ.get("API_THROTTLE", "60/min")},
    # Number of proxies in front of the app, so the throttle sees the real client IP.
    "NUM_PROXIES": int(os.environ.get("NUM_PROXIES", "0")),
    "EXCEPTION_HANDLER": "apps.api.exceptions.handler",
}

# --- App-specific configuration ---
MAPBOX_TOKEN = os.environ.get("MAPBOX_TOKEN", "")
TRUCK_DURATION_FACTOR = float(os.environ.get("TRUCK_DURATION_FACTOR", "1.15"))
WEATHER_CACHE_TTL_S = int(os.environ.get("WEATHER_CACHE_TTL_S", "1800"))
# Optional paid Open-Meteo key (uses customer-api.open-meteo.com). Free tier is limited per IP.
OPEN_METEO_API_KEY = os.environ.get("OPEN_METEO_API_KEY", "")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "loggers": {"apps": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO"),
                         "propagate": False}},
}
