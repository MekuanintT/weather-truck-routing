"""Small shared HTTP helper: one retry for transient failures."""
from __future__ import annotations

import time
from typing import Optional

import httpx

TRANSIENT_STATUSES = (502, 503, 504)


def get_with_retry(http: httpx.Client, url: str, params: dict, attempts: int = 2,
                   backoff_s: float = 0.4) -> httpx.Response:
    """GET with a short retry on timeouts, connection errors and 502/503/504.

    Returns the last response (the caller maps status codes to errors) or re-raises the last
    transport error. Client errors (4xx, including 429) are never retried.
    """
    last_exc: Optional[Exception] = None
    for attempt in range(attempts):
        last_attempt = attempt == attempts - 1
        try:
            resp = http.get(url, params=params)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            if last_attempt:
                raise
        else:
            if resp.status_code not in TRANSIENT_STATUSES or last_attempt:
                return resp
        time.sleep(backoff_s)
    raise last_exc or RuntimeError("unreachable")   # pragma: no cover
