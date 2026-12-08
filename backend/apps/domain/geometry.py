"""Distance, checkpoint sampling and ETA calculation. Pure Python."""
from __future__ import annotations

import bisect
import math
from datetime import datetime, timedelta
from typing import List, Sequence, Tuple

from .models import Checkpoint

LatLon = Tuple[float, float]
EARTH_RADIUS_MI = 3958.8
DEFAULT_TRUCK_FACTOR = 1.15  # car-profile duration -> truck duration


def haversine_mi(a: LatLon, b: LatLon) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(h))


def route_distance_mi(coords: Sequence[LatLon]) -> float:
    """Length of a polyline in miles (sum of haversine segments)."""
    return sum(haversine_mi(a, b) for a, b in zip(coords, coords[1:], strict=False))


def eta_at(depart: datetime, drive_seconds: float,
           truck_factor: float = DEFAULT_TRUCK_FACTOR) -> datetime:
    """Arrival time after `drive_seconds` of car-profile driving, scaled for a truck."""
    return depart + timedelta(seconds=drive_seconds * truck_factor)


def build_cumulative(coords: Sequence[LatLon],
                     seg_durations_s: Sequence[float]) -> Tuple[List[float], List[float]]:
    """Cumulative distance (mi) and time (s) at every vertex.

    seg_durations_s has len(coords) - 1 entries (Mapbox `annotations=duration`).
    """
    if len(coords) < 2:
        raise ValueError("A route needs at least two coordinates")
    if len(seg_durations_s) != len(coords) - 1:
        raise ValueError("seg_durations_s must have len(coords) - 1 entries")
    dist, time = [0.0], [0.0]
    for i in range(1, len(coords)):
        dist.append(dist[-1] + haversine_mi(coords[i - 1], coords[i]))
        time.append(time[-1] + seg_durations_s[i - 1])
    return dist, time


def checkpoint_marks(total_mi: float, interval_mi: float) -> List[float]:
    """0, interval, 2*interval ... plus the destination (never a duplicate)."""
    if interval_mi <= 0:
        raise ValueError("interval must be positive")
    marks = [0.0]
    d = interval_mi
    while d < total_mi - 1e-9:
        marks.append(d)
        d += interval_mi
    if total_mi > 1e-9:
        marks.append(total_mi)
    return marks


def sample_checkpoints(coords: Sequence[LatLon], dist: Sequence[float],
                       time: Sequence[float], interval_mi: float,
                       depart: datetime,
                       truck_factor: float = DEFAULT_TRUCK_FACTOR) -> List[Checkpoint]:
    """Interpolate a position and ETA at every checkpoint mile."""
    out: List[Checkpoint] = []
    last = len(dist) - 1
    for m in checkpoint_marks(dist[-1], interval_mi):
        i = min(last, max(1, bisect.bisect_left(dist, m)))
        seg = dist[i] - dist[i - 1]
        t = 0.0 if seg < 1e-9 else min(1.0, max(0.0, (m - dist[i - 1]) / seg))
        lat = coords[i - 1][0] + t * (coords[i][0] - coords[i - 1][0])
        lon = coords[i - 1][1] + t * (coords[i][1] - coords[i - 1][1])
        secs = time[i - 1] + t * (time[i] - time[i - 1])
        out.append(Checkpoint(mile=m, lat=lat, lon=lon, eta=eta_at(depart, secs, truck_factor)))
    return out


def offset_waypoint(origin: LatLon, dest: LatLon, fraction: float = 0.15,
                    side: int = 1) -> LatLon:
    """A point beside the midpoint, perpendicular to origin->dest.

    `fraction` is the offset as a share of the straight-line length; `side` is +1/-1.
    Used to coax the routing API into returning alternative corridors.
    """
    mid_lat = (origin[0] + dest[0]) / 2
    mid_lon = (origin[1] + dest[1]) / 2
    coslat = max(1e-6, math.cos(math.radians(mid_lat)))
    dx = (dest[1] - origin[1]) * coslat
    dy = dest[0] - origin[0]
    length = math.hypot(dx, dy) or 1e-9
    px, py = -dy / length, dx / length          # unit perpendicular (in degrees, lon scaled)
    off = fraction * length * side
    return (mid_lat + py * off, mid_lon + px * off / coslat)


def route_overlap(a: Sequence[LatLon], b: Sequence[LatLon], cell_deg: float = 0.05) -> float:
    """Share (0..1) of route A's vertices that lie within ~one grid cell of route B.

    Spatial-hash approximation (0.05 deg ~ 3.5 mi) that is O(n) and good enough to
    tell "same road" from "different corridor".
    """
    def cell(p: LatLon):
        return (int(math.floor(p[0] / cell_deg)), int(math.floor(p[1] / cell_deg)))

    b_cells = {cell(p) for p in b}
    step = max(1, len(a) // 500)
    sample = a[::step]
    hits = 0
    for p in sample:
        ci, cj = cell(p)
        if any((ci + di, cj + dj) in b_cells for di in (-1, 0, 1) for dj in (-1, 0, 1)):
            hits += 1
    return hits / len(sample) if sample else 0.0


def simplify_polyline(coords: Sequence[LatLon], tol_deg: float) -> List[LatLon]:
    """Douglas-Peucker simplification (iterative). Endpoints are always kept.

    `tol_deg` is the maximum allowed deviation in degrees (0.0003 deg ~ 33 m).
    """
    n = len(coords)
    if n < 3:
        return list(coords)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        ay, ax = coords[a]
        by, bx = coords[b]
        coslat = math.cos(math.radians((ay + by) / 2))
        dx, dy = (bx - ax) * coslat, by - ay
        seg_len = math.hypot(dx, dy)
        best, best_i = -1.0, a
        for i in range(a + 1, b):
            py, px = coords[i]
            ex, ey = (px - ax) * coslat, py - ay
            d = math.hypot(ex, ey) if seg_len < 1e-12 else abs(dx * ey - dy * ex) / seg_len
            if d > best:
                best, best_i = d, i
        if best > tol_deg:
            keep[best_i] = True
            stack.append((a, best_i))
            stack.append((best_i, b))
    return [c for c, k in zip(coords, keep, strict=True) if k]


def simplify_to_limit(coords: Sequence[LatLon], max_points: int = 5000,
                      tol_deg: float = 0.0003) -> List[LatLon]:
    """Simplify, doubling the tolerance until the result has at most `max_points` vertices."""
    out = simplify_polyline(coords, tol_deg)
    while len(out) > max_points and tol_deg < 0.5:
        tol_deg *= 2
        out = simplify_polyline(coords, tol_deg)
    return out
