"""Settings for the test suite: deterministic, no .env needed, never touches real services."""
import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-secret-key")
os.environ.pop("REDIS_URL", None)          # tests always use the in-memory cache

from .settings import *  # noqa: E402,F401,F403
