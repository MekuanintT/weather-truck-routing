import math
from datetime import datetime, timedelta, timezone

import pytest
from django.core.cache import cache

from apps.services.mapbox import RawRoute
from apps.services.openmeteo import key_for


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def make_route(lat0, lon0, lat1, lon1, bulge=0.0, n=60, speed_mph=60.0, summary=""):
    """Synthetic route from (lat0,lon0) to (lat1,lon1); `bulge` bends it sideways (degrees lat)."""
    from apps.domain.geometry import haversine_mi
    coords = []
    for i in range(n + 1):
        t = i / n
        coords.append((lat0 + t * (lat1 - lat0) + bulge * math.sin(math.pi * t),
                       lon0 + t * (lon1 - lon0)))
    seg_mi = [haversine_mi(coords[i], coords[i + 1]) for i in range(n)]
    total = sum(seg_mi)
    durs = [m / speed_mph * 3600 for m in seg_mi]
    return RawRoute(coords=coords, seg_durations_s=durs, distance_mi=total,
                    duration_s=sum(durs), summary=summary)


class FakeSeries:
    def __init__(self, fn, lat, lon):
        self.fn, self.lat, self.lon = fn, lat, lon

    def value_at(self, when):
        return self.fn(self.lat, self.lon, when)


class FakeWeather:
    """fn(lat, lon, when) -> (wind, rain, snow) or None."""
    def __init__(self, fn):
        self.fn = fn
        self.calls = 0

    def series_map(self, points):
        self.calls += 1
        return {key_for(la, lo): FakeSeries(self.fn, *key_for(la, lo)) for la, lo in points}


class FakeDirections:
    def __init__(self, routes, geocode_hits=None):
        self.routes = routes
        self.geocode_hits = geocode_hits
        self.geocode_queries = []

    def directions(self, origin, dest):
        return self.routes

    def geocode(self, q, limit=5):
        self.geocode_queries.append(q)
        if isinstance(self.geocode_hits, dict):          # per-query answers
            return self.geocode_hits.get(q, [])
        if self.geocode_hits is not None:
            return self.geocode_hits
        return [{"label": "Denver, Colorado", "lat": 39.74, "lon": -104.99}]


def future(hours=2):
    return datetime.now(timezone.utc) + timedelta(hours=hours)
