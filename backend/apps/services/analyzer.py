"""Orchestrates the whole pipeline for one trip.

directions -> checkpoints (with ETAs) -> batched weather -> risk per checkpoint
-> mile accounting -> ranking -> JSON-ready payload.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple, Union

from django.conf import settings

from apps.domain.geometry import (build_cumulative, haversine_mi, sample_checkpoints,
                                  simplify_to_limit)
from apps.domain.models import Checkpoint, RouteAnalysis, WeatherCondition
from apps.domain.ranking import recommend, safety_status, summarize
from apps.domain.risk import UNKNOWN_LEVEL, Risk, assess_weather
from .errors import InvalidTripError, PlaceNotFoundError
from .mapbox import MapboxClient, RawRoute
from .openmeteo import FORECAST_DAYS, OpenMeteoClient, key_for

logger = logging.getLogger(__name__)

LatLon = Tuple[float, float]
Place = Union[str, LatLon]       # a place name to geocode, or (lat, lon)
MAX_HEATMAP_POINTS = 300
MIN_HEATMAP_SPACING_MI = 10.0
MAX_GEOMETRY_POINTS = 5000      # per route, for drawing only; risk uses the full geometry


@dataclass
class Services:
    directions: MapboxClient
    weather: OpenMeteoClient


def get_services() -> Services:
    return Services(MapboxClient(settings.MAPBOX_TOKEN), OpenMeteoClient())


# ---------------------------------------------------------------- helpers
def _prepare(raw: RawRoute, interval_mi: float, depart: datetime,
             truck_factor: float) -> Tuple[List[Checkpoint], List[float]]:
    """Checkpoints for one route, with distance/time scaled to Mapbox's own totals."""
    dist, time = build_cumulative(raw.coords, raw.seg_durations_s)
    if dist[-1] > 0:
        dist = [d * raw.distance_mi / dist[-1] for d in dist]
    if time[-1] > 0:
        time = [t * raw.duration_s / time[-1] for t in time]
    return sample_checkpoints(raw.coords, dist, time, interval_mi, depart, truck_factor), dist


def _apply_weather(checkpoints: List[Checkpoint], smap: Dict, weight_lb: float) -> None:
    for c in checkpoints:
        series = smap.get(key_for(c.lat, c.lon))
        v = series.value_at(c.eta) if series else None
        if v is None:
            # Beyond the forecast horizon, or the provider returned no value: flagged as unknown,
            # never guessed and never counted as safe.
            c.forecast_available = False
            c.level = UNKNOWN_LEVEL
            continue
        c.weather = WeatherCondition(wind_mph=v[0], rain_in_hr=v[1], snow_in_hr=v[2])
        r = assess_weather(c.weather, weight_lb)
        c.level = int(r["level"])
        c.components = {k: int(val) for k, val in r["components"].items()}
        c.escalated_by_load = r["escalated_by_load"]


def _corridor_points(raws: List[RawRoute], dists: List[List[float]]) -> List[dict]:
    """Evenly spaced points along all routes (de-duplicated per weather cell, <= 300)."""
    per_route = max(1, MAX_HEATMAP_POINTS // max(1, len(raws)))
    seen, points = set(), []
    for raw, dist in zip(raws, dists, strict=True):
        interval = max(MIN_HEATMAP_SPACING_MI, dist[-1] / per_route)
        flat_time = [i * 0.0 for i in range(len(dist))]
        for cp in sample_checkpoints(raw.coords, dist, flat_time, interval,
                                     datetime.now(timezone.utc)):
            k = key_for(cp.lat, cp.lon)
            if k not in seen:
                seen.add(k)
                points.append({"lat": round(cp.lat, 4), "lon": round(cp.lon, 4)})
    return points[:MAX_HEATMAP_POINTS]


def _checkpoint_payload(c: Checkpoint) -> dict:
    return {
        "mile": round(c.mile, 1), "lat": round(c.lat, 5), "lon": round(c.lon, 5),
        "eta": c.eta.isoformat(),
        "wind_mph": None if c.weather is None else round(c.weather.wind_mph, 1),
        "rain_in_hr": None if c.weather is None else round(c.weather.rain_in_hr, 3),
        "snow_in_hr": None if c.weather is None else round(c.weather.snow_in_hr, 2),
        "level": c.level,
        "level_name": "unknown" if c.level == UNKNOWN_LEVEL else Risk(c.level).name.lower(),
        "components": {k: Risk(v).name.lower() for k, v in c.components.items()},
        "escalated_by_load": c.escalated_by_load,
        "forecast_available": c.forecast_available,
    }


def _route_payload(a: RouteAnalysis, raw: RawRoute, depart: datetime) -> dict:
    last = a.checkpoints[-1]
    return {
        "id": a.id,
        "label": raw.summary or f"Route {a.id}",
        "summary": {
            "distance_mi": round(a.distance_mi, 1),
            "duration_s": round(a.duration_s),
            "depart": depart.isoformat(),
            "eta": last.eta.isoformat(),
            "miles_by_level": {Risk(k).name.lower(): round(v, 1)
                               for k, v in a.miles_by_level.items() if k != UNKNOWN_LEVEL},
            "unknown_miles": round(a.miles_by_level.get(UNKNOWN_LEVEL, 0.0), 1),
            "severe_miles": round(a.miles_by_level[int(Risk.SEVERE)], 1),
            "high_miles": round(a.miles_by_level[int(Risk.HIGH)], 1),
            "avg_risk": round(a.avg_risk, 2),
            "safety_status": safety_status(a.miles_by_level),
            "has_no_travel": round(a.miles_by_level[int(Risk.NO_TRAVEL)]) > 0,
            "forecast_complete": all(c.forecast_available for c in a.checkpoints),
        },
        "geometry": {"type": "LineString",
                     "coordinates": [[round(lon, 5), round(lat, 5)]
                                     for lat, lon in simplify_to_limit(raw.coords, MAX_GEOMETRY_POINTS)]},
        "checkpoints": [_checkpoint_payload(c) for c in a.checkpoints],
    }


def resolve_place(place: Place, directions, role: str) -> Dict:
    """Geocode a place name, or pass coordinates through. Returns {label, lat, lon}."""
    if isinstance(place, str):
        hits = directions.geocode(place, limit=1)
        if not hits:
            raise PlaceNotFoundError(f"Couldn't find a place matching '{place}' for the {role}. "
                                     "Try adding the city and country.")
        h = hits[0]
        return {"label": h["label"], "lat": h["lat"], "lon": h["lon"]}
    return {"label": None, "lat": place[0], "lon": place[1]}


# ---------------------------------------------------------------- pipeline
def analyze_trip(origin: Place, destination: Place, departure: datetime,
                 weight_lb: float, interval_mi: int = 25,
                 services: Optional[Services] = None,
                 truck_factor: Optional[float] = None) -> dict:
    started = time.monotonic()
    services = services or get_services()
    truck_factor = truck_factor or settings.TRUCK_DURATION_FACTOR
    depart = departure.astimezone(timezone.utc)

    start = resolve_place(origin, services.directions, "start")
    end = resolve_place(destination, services.directions, "end")
    if haversine_mi((start["lat"], start["lon"]), (end["lat"], end["lon"])) < 1.0:
        raise InvalidTripError("Start and end are too close together to plan a route.")

    raws = services.directions.directions((start["lat"], start["lon"]), (end["lat"], end["lon"]))

    prepared = [_prepare(raw, interval_mi, depart, truck_factor) for raw in raws]
    all_points = [(c.lat, c.lon) for cps, _ in prepared for c in cps]
    smap = services.weather.series_map(all_points)       # one batched, cached fetch

    analyses: List[RouteAnalysis] = []
    for idx, (raw, (cps, _)) in enumerate(zip(raws, prepared, strict=True)):
        _apply_weather(cps, smap, weight_lb)
        route_id = chr(ord("A") + idx)
        duration = raw.duration_s * truck_factor
        analyses.append(summarize(route_id, raw.distance_mi, duration, cps))

    rec = recommend(analyses)
    logger.info("analysis: routes=%d checkpoints=%d weather_cells=%d unknown_checkpoints=%d took=%.2fs",
                len(analyses), len(all_points), len(smap),
                sum(1 for a in analyses for c in a.checkpoints if not c.forecast_available),
                time.monotonic() - started)

    warnings = []
    missing = sum(1 for a in analyses for c in a.checkpoints if not c.forecast_available)
    if missing:
        warnings.append(f"{missing} checkpoint(s) have no forecast (beyond the {FORECAST_DAYS}-day "
                        "forecast window, or missing from the weather service). They are shown as "
                        "unknown, not as safe, and are left out of the average risk.")
    if len(analyses) < 3:
        warnings.append(f"Only {len(analyses)} distinct route(s) could be found for this trip.")

    return {
        "origin": start,
        "destination": end,
        "recommended_route_id": rec.route_id,
        "ranked_route_ids": rec.ranked_ids,
        "explanation": rec.explanation,
        "delay_or_avoid": rec.delay_or_avoid,
        "warnings": warnings,
        "settings": {"interval_mi": interval_mi, "truck_duration_factor": truck_factor,
                     "load_weight_lb": weight_lb},
        "routes": [_route_payload(a, raw, depart) for a, raw in zip(analyses, raws, strict=True)],
        "heatmap_points": _corridor_points(raws, [d for _, d in prepared]),
    }
