"""Corridor heatmap: risk level for every corridor point for each hour 0..48."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, Sequence, Tuple

from apps.domain.risk import assess
from .openmeteo import key_for

HOURS = 48


def build_heatmap(points: Sequence[Tuple[float, float]], departure: datetime,
                  weight_lb: float, weather) -> Dict:
    """Hour 0 is the departure hour (UTC); each point gets 49 risk levels (None = no forecast).

    Hour N describes the hour STARTING at that time, so it is evaluated at its midpoint. That is
    the same hour a checkpoint with an ETA inside it is scored against: wind is interpolated at
    the midpoint and rain/snow use that hour's sum.
    """
    base = departure.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    times = [base + timedelta(hours=h) for h in range(HOURS + 1)]
    smap = weather.series_map(points)

    out = []
    for lat, lon in points:
        series = smap.get(key_for(lat, lon))
        scores = []
        for t in times:
            v = series.value_at(t + timedelta(minutes=30)) if series else None
            scores.append(None if v is None else int(assess(v[0], v[1], v[2], weight_lb)["level"]))
        out.append({"lat": lat, "lon": lon, "scores": scores})
    return {"base_time": base.isoformat(), "hours": list(range(HOURS + 1)),
            "times": [t.isoformat() for t in times], "points": out}
