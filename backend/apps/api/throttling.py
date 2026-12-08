import logging

from rest_framework.throttling import AnonRateThrottle

logger = logging.getLogger(__name__)


class ResilientAnonRateThrottle(AnonRateThrottle):
    """Rate limiting is a safeguard, not a requirement.

    If the cache backend is unreachable (for example Redis is configured but not running),
    let the request through and log a warning instead of failing every API call.
    """

    def allow_request(self, request, view):
        try:
            return super().allow_request(request, view)
        except Exception:  # noqa: BLE001 - any cache/backend outage must not take the API down
            logger.warning("Rate limiting skipped: cache backend unavailable", exc_info=True)
            return True
