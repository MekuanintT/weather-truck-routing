"""Mapbox geocoding + directions client.

`directions()` returns up to 3 distinct routes. Mapbox often returns only 1-2
alternatives on long hauls, so we request extra routes through a via-waypoint placed
beside the midpoint and drop any that overlap an existing route by >90%.
"""
from __future__ import annotations

import contextlib
import logging
import time
from typing import List, Optional, Sequence, Tuple
from urllib.parse import quote

import httpx

from apps.domain.geometry import haversine_mi, offset_waypoint, route_overlap
from apps.domain.models import RouteOption
from .errors import ConfigError, NoRouteError, UpstreamError
from .http import get_with_retry

logger = logging.getLogger(__name__)

LatLon = Tuple[float, float]
BASE_URL = "https://api.mapbox.com"
METERS_PER_MILE = 1609.344
MAX_ROUTES = 3
# Provider alternatives are only dropped when they are practically the same road; our own
# waypoint-based fallbacks are held to a stricter standard because they are less trustworthy.
PROVIDER_DUPLICATE_OVERLAP = 0.97
FALLBACK_DUPLICATE_OVERLAP = 0.90
MAX_DETOUR_RATIO = 1.5          # a fallback route may be at most 1.5x the fastest in distance or time
DIRECTIONS_BUDGET_S = 25.0      # stop trying fallbacks after this long (gunicorn kills requests at 60 s)


RawRoute = RouteOption   # backwards-compatible alias


class MapboxClient:
    def __init__(self, token: str, http: Optional[httpx.Client] = None,
                 timeout: Optional[httpx.Timeout] = None):
        if not token:
            raise ConfigError("MAPBOX_TOKEN is not configured")
        self.token = token
        self.http = http or httpx.Client(timeout=timeout or httpx.Timeout(15.0, connect=5.0))

    # ---------- low level ----------
    def _get(self, path: str, params: dict) -> dict:
        params = {**params, "access_token": self.token}
        try:
            resp = get_with_retry(self.http, f"{BASE_URL}{path}", params)
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise UpstreamError(f"Could not reach Mapbox: {exc}") from exc
        if resp.status_code == 401:
            raise ConfigError("Mapbox rejected the access token")
        if resp.status_code == 403:
            raise ConfigError("Mapbox denied access. Check the token's scopes and any URL restrictions.")
        if resp.status_code == 429:
            raise UpstreamError("Mapbox rate limit reached, try again shortly")
        if resp.status_code >= 400:
            msg = ""
            with contextlib.suppress(ValueError):
                msg = resp.json().get("message", "")
            if resp.status_code == 422 or "NoRoute" in msg:
                raise NoRouteError(msg or "No route found between these points")
            raise UpstreamError(f"Mapbox error {resp.status_code}: {msg or resp.text[:120]}")
        try:
            return resp.json()
        except ValueError as exc:
            raise UpstreamError("Mapbox returned invalid JSON") from exc

    # ---------- geocoding ----------
    def geocode(self, query: str, limit: int = 5) -> List[dict]:
        data = self._get(f"/geocoding/v5/mapbox.places/{quote(query, safe='')}.json",
                         {"limit": limit, "autocomplete": "true"})
        try:
            return [{"label": f["place_name"], "lon": f["center"][0], "lat": f["center"][1]}
                    for f in data.get("features", [])]
        except (KeyError, IndexError, TypeError) as exc:
            raise UpstreamError("Mapbox returned an unexpected geocoding response") from exc

    # ---------- directions ----------
    def _request_routes(self, points: Sequence[LatLon], alternatives: bool) -> List[RawRoute]:
        coords = ";".join(f"{lon},{lat}" for lat, lon in points)
        data = self._get(f"/directions/v5/mapbox/driving/{coords}", {
            "alternatives": "true" if alternatives else "false",
            "geometries": "geojson", "overview": "full",
            "annotations": "duration", "steps": "false"})
        if data.get("code") == "NoRoute" or not data.get("routes"):
            raise NoRouteError("No drivable route found between these points")
        if data.get("code") not in (None, "Ok"):
            raise UpstreamError(f"Mapbox returned code {data.get('code')}")
        return [self._parse_route(r) for r in data["routes"]]

    @staticmethod
    def _parse_route(r: dict) -> RawRoute:
        coords = [(lat, lon) for lon, lat in r["geometry"]["coordinates"]]
        if len(coords) < 2:
            raise UpstreamError("Mapbox returned a degenerate route")
        durs: List[float] = []
        summaries: List[str] = []
        for leg in r.get("legs", []):
            durs.extend(leg.get("annotation", {}).get("duration", []))
            if leg.get("summary") and (not summaries or summaries[-1] != leg["summary"]):
                summaries.append(leg["summary"])
        if len(durs) != len(coords) - 1:
            # Annotation missing/misaligned: spread total duration by segment length.
            lens = [haversine_mi(coords[i], coords[i + 1]) for i in range(len(coords) - 1)]
            total = sum(lens) or 1.0
            durs = [r["duration"] * ln / total for ln in lens]
        return RouteOption(coords=coords, seg_durations_s=[float(d) for d in durs],
                        distance_mi=r["distance"] / METERS_PER_MILE,
                        duration_s=float(r["duration"]), summary=" → ".join(summaries))

    @staticmethod
    def _is_distinct(candidate: RawRoute, existing: Sequence[RawRoute], limit: float) -> bool:
        """False when the candidate follows the same roads as an existing route (in either direction)."""
        return all(route_overlap(candidate.coords, e.coords) <= limit
                   and route_overlap(e.coords, candidate.coords) <= limit
                   for e in existing)

    @staticmethod
    def _is_reasonable_detour(candidate: RawRoute, fastest: RawRoute) -> bool:
        return (candidate.distance_mi <= MAX_DETOUR_RATIO * fastest.distance_mi
                and candidate.duration_s <= MAX_DETOUR_RATIO * fastest.duration_s)

    def directions(self, origin: LatLon, dest: LatLon) -> List[RawRoute]:
        started = time.monotonic()
        provided = self._request_routes([origin, dest], alternatives=True)[:MAX_ROUTES]
        routes: List[RawRoute] = []
        for r in provided:                      # never present near-identical lines as alternatives
            if self._is_distinct(r, routes, PROVIDER_DUPLICATE_OVERLAP):
                routes.append(r)
        if len(routes) >= MAX_ROUTES:
            return routes
        # Fallback: ask for routes via waypoints on either side of the midpoint.
        for fraction in (0.12, 0.25):
            for side in (1, -1):
                if len(routes) >= MAX_ROUTES:
                    return routes
                if time.monotonic() - started > DIRECTIONS_BUDGET_S:
                    logger.warning("Directions fallback stopped: time budget used")
                    return routes
                via = offset_waypoint(origin, dest, fraction, side)
                try:
                    candidates = self._request_routes([origin, via, dest], alternatives=False)
                except (NoRouteError, UpstreamError):
                    continue  # an unroutable via point is fine, try the next one
                if (candidates and self._is_reasonable_detour(candidates[0], routes[0])
                        and self._is_distinct(candidates[0], routes, FALLBACK_DUPLICATE_OVERLAP)):
                    routes.append(candidates[0])
        return routes
