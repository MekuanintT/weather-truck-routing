"""Open-Meteo hourly forecast client with batching, caching and explicit unit handling.

Facts this module relies on (Open-Meteo forecast API documentation):
  * ``wind_speed_10m`` is an INSTANT value -> linear interpolation between hours is correct.
  * ``rain``, ``showers`` and ``snowfall`` are PRECEDING-HOUR SUMS: the value stamped 11:00
    describes 10:00-11:00. They are therefore never interpolated; an ETA uses the hour that
    contains it.
  * ``precipitation`` = rain + showers + snowfall water equivalent, so ``rain + showers`` is the
    liquid rate and nothing is double-counted.
  * ``snowfall`` is snow depth (cm by default; inches with ``precipitation_unit=inch``).
Units are never assumed: every response is read through its own ``hourly_units`` and converted
to mph and inches, and an unrecognised unit is an error rather than a guess.

Weather is cached per ~0.1 degree grid cell (~7 mi). All times are UTC. Missing (null) values
mean "unknown": they are never turned into zero.
"""
from __future__ import annotations

import logging
import math
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import httpx
from django.conf import settings
from django.core.cache import cache as default_cache

from .errors import UpstreamError
from .http import get_with_retry

logger = logging.getLogger(__name__)

URL = "https://api.open-meteo.com/v1/forecast"
COMMERCIAL_URL = "https://customer-api.open-meteo.com/v1/forecast"
# The free tier is limited per IP address, and shared hosts (Render's free plan) share IPs, so a 429
# is often momentary. Wait and retry a couple of times before giving up.
RATE_LIMIT_RETRIES = 2
MAX_RETRY_WAIT_S = 8.0
# Forecast days are counted from 00:00 UTC today. 9 days guarantees at least 192 h ahead of "now",
# enough for the latest allowed departure (5 days) plus the 48-hour heatmap and its final hour.
FORECAST_DAYS = 9
BATCH_SIZE = 50
HOURLY_VARS = "wind_speed_10m,rain,showers,snowfall"

CellKey = Tuple[float, float]
Weather = Tuple[float, float, float]   # (wind mph, rain in/hr, snow in/hr)

_WIND_TO_MPH = {"mp/h": 1.0, "mph": 1.0, "km/h": 0.621371192, "kmh": 0.621371192,
                "m/s": 2.236936292, "ms": 2.236936292, "kn": 1.150779448, "kt": 1.150779448}
_LENGTH_TO_INCH = {"inch": 1.0, "in": 1.0, "mm": 1 / 25.4, "cm": 1 / 2.54}


def _rate_limit_wait(resp: httpx.Response, attempt: int) -> float:
    """Seconds to wait after a 429: the Retry-After header when present, else 3s, 6s, ..."""
    try:
        wait = float(resp.headers.get("Retry-After", ""))
    except ValueError:
        wait = 3.0 * (attempt + 1)
    return max(0.5, min(wait, MAX_RETRY_WAIT_S))


def key_for(lat: float, lon: float) -> CellKey:
    return (round(lat, 1), round(lon, 1))


def _factor(table: Dict[str, float], unit, variable: str) -> float:
    f = table.get(str(unit).strip().lower()) if unit is not None else None
    if f is None:
        raise UpstreamError(f"Open-Meteo reported an unsupported unit {unit!r} for {variable}")
    return f


def _scale(values: Sequence[Optional[float]], factor: float) -> List[Optional[float]]:
    return [None if v is None else v * factor for v in values]


def _add(a: Sequence[Optional[float]], b: Sequence[Optional[float]]) -> List[Optional[float]]:
    return [None if x is None or y is None else x + y for x, y in zip(a, b, strict=True)]


@dataclass
class HourlySeries:
    """Hourly weather for one grid cell, in mph and inches. None = unknown."""
    start: datetime
    wind: List[Optional[float]]    # instant value at each stamp
    rain: List[Optional[float]]    # in/hr: sum over the hour ENDING at each stamp
    snow: List[Optional[float]]    # in/hr: sum over the hour ENDING at each stamp

    @property
    def end(self) -> datetime:
        return self.start + timedelta(hours=len(self.wind) - 1)

    def value_at(self, when: datetime) -> Optional[Weather]:
        """Weather at `when`, or None when it is unknown or beyond the forecast horizon.

        Wind is interpolated between the two surrounding stamps. Rain and snow come from the
        hour that contains `when` (the stamp at ceil(offset)), because they are hourly sums.
        """
        offset = (when - self.start).total_seconds() / 3600.0
        last = len(self.wind) - 1
        if offset > last + 1e-6:
            return None
        offset = max(0.0, offset)
        i = min(int(offset), last)
        j = min(i + 1, last)
        w0, w1 = self.wind[i], self.wind[j]
        k = min(math.ceil(offset - 1e-9), last)
        rain, snow = self.rain[k], self.snow[k]
        if w0 is None or w1 is None or rain is None or snow is None:
            return None
        return w0 + (offset - i) * (w1 - w0), rain, snow

    def to_dict(self) -> dict:
        return {"start": self.start.isoformat(), "wind": self.wind, "rain": self.rain, "snow": self.snow}

    @classmethod
    def from_dict(cls, d: dict) -> "HourlySeries":
        return cls(datetime.fromisoformat(d["start"]), d["wind"], d["rain"], d["snow"])


def parse_location(loc: dict) -> HourlySeries:
    """Turn one Open-Meteo location object into an HourlySeries in mph / inches."""
    try:
        h, units = loc["hourly"], loc.get("hourly_units")
        if not isinstance(units, dict):
            raise UpstreamError("Open-Meteo did not report the units of its values")
        times = h["time"]
        start = datetime.fromisoformat(times[0]).replace(tzinfo=timezone.utc)
        n = len(times)
        end = datetime.fromisoformat(times[-1]).replace(tzinfo=timezone.utc)
        if n < 2 or end - start != timedelta(hours=n - 1):
            raise UpstreamError("Open-Meteo returned a non-hourly or gapped time series")

        wind = _scale(h["wind_speed_10m"], _factor(_WIND_TO_MPH, units.get("wind_speed_10m"), "wind"))
        rain = _scale(h["rain"], _factor(_LENGTH_TO_INCH, units.get("rain"), "rain"))
        showers = _scale(h["showers"], _factor(_LENGTH_TO_INCH, units.get("showers"), "showers"))
        snow = _scale(h["snowfall"], _factor(_LENGTH_TO_INCH, units.get("snowfall"), "snowfall"))
        if not (len(wind) == len(rain) == len(showers) == len(snow) == n):
            raise UpstreamError("Open-Meteo series have different lengths")
    except UpstreamError:
        raise
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise UpstreamError("Open-Meteo response had an unexpected shape") from exc
    return HourlySeries(start, wind, _add(rain, showers), snow)


class OpenMeteoClient:
    def __init__(self, http: Optional[httpx.Client] = None, cache=None,
                 ttl: Optional[int] = None, timeout: Optional[httpx.Timeout] = None):
        self.http = http or httpx.Client(timeout=timeout or httpx.Timeout(15.0, connect=5.0))
        self.cache = cache or default_cache
        self.ttl = ttl if ttl is not None else settings.WEATHER_CACHE_TTL_S

    @staticmethod
    def _cache_key(cell: CellKey) -> str:
        return f"om2:{cell[0]:.1f}:{cell[1]:.1f}"   # "om2": schema changed (nullable values)

    def _fetch_batch(self, cells: Sequence[CellKey]) -> Dict[CellKey, HourlySeries]:
        params = {
            "latitude": ",".join(f"{c[0]:.1f}" for c in cells),
            "longitude": ",".join(f"{c[1]:.1f}" for c in cells),
            "hourly": HOURLY_VARS, "wind_speed_unit": "mph",
            "precipitation_unit": "inch", "timezone": "UTC",
            "forecast_days": FORECAST_DAYS,
        }
        api_key = getattr(settings, "OPEN_METEO_API_KEY", "")
        url = COMMERCIAL_URL if api_key else URL
        if api_key:
            params["apikey"] = api_key
        try:
            for attempt in range(RATE_LIMIT_RETRIES + 1):
                resp = get_with_retry(self.http, url, params)
                if resp.status_code != 429 or attempt == RATE_LIMIT_RETRIES:
                    break
                wait = _rate_limit_wait(resp, attempt)
                logger.warning("Open-Meteo rate limited (attempt %d); retrying in %.1fs", attempt + 1, wait)
                time.sleep(wait)
        except httpx.HTTPError as exc:
            raise UpstreamError(f"Could not reach Open-Meteo: {exc}") from exc
        if resp.status_code == 429:
            raise UpstreamError("The weather service rate limit was reached. Try again in a minute.")
        if resp.status_code >= 400:
            raise UpstreamError(f"Open-Meteo error {resp.status_code}: {resp.text[:120]}")
        try:
            payload = resp.json()
        except ValueError as exc:
            raise UpstreamError("Open-Meteo returned invalid JSON") from exc
        if isinstance(payload, dict):      # a single location comes back as an object
            payload = [payload]
        if len(payload) != len(cells):
            raise UpstreamError("Open-Meteo returned an unexpected number of locations")
        return {cell: parse_location(loc) for cell, loc in zip(cells, payload, strict=True)}

    def series_map(self, points: Iterable[Tuple[float, float]]) -> Dict[CellKey, HourlySeries]:
        """Hourly series for every distinct grid cell touched by `points`."""
        cells = list(dict.fromkeys(key_for(lat, lon) for lat, lon in points))
        result: Dict[CellKey, HourlySeries] = {}

        try:
            cached = self.cache.get_many([self._cache_key(c) for c in cells])
        except Exception:  # noqa: BLE001 - the cache is an optimisation; an outage is just a miss
            logger.warning("Weather cache unavailable; fetching without it", exc_info=True)
            cached = {}
        missing: List[CellKey] = []
        for c in cells:
            hit = cached.get(self._cache_key(c))
            if hit:
                result[c] = HourlySeries.from_dict(hit)
            else:
                missing.append(c)

        if missing:
            batches = [missing[i:i + BATCH_SIZE] for i in range(0, len(missing), BATCH_SIZE)]
            with ThreadPoolExecutor(max_workers=min(4, len(batches))) as pool:
                fetched_batches = list(pool.map(self._fetch_batch, batches))
            fresh: Dict[CellKey, HourlySeries] = {}
            for fb in fetched_batches:
                fresh.update(fb)
            try:
                self.cache.set_many({self._cache_key(c): s.to_dict() for c, s in fresh.items()},
                                    timeout=self.ttl)
            except Exception:  # noqa: BLE001
                logger.warning("Weather cache unavailable; results not cached", exc_info=True)
            result.update(fresh)
        return result
