import math
from datetime import datetime, timezone

import pytest

from apps.domain.geometry import (build_cumulative, checkpoint_marks, eta_at, haversine_mi,
                                  route_distance_mi, sample_checkpoints, simplify_polyline,
                                  simplify_to_limit)

DEPART = datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc)


def test_haversine_known_distance():
    # Denver -> Chicago is roughly 920 miles in a straight line
    d = haversine_mi((39.7392, -104.9903), (41.8781, -87.6298))
    assert 900 < d < 940


def test_marks_include_start_and_destination_without_duplicates():
    assert checkpoint_marks(100, 25) == [0.0, 25, 50, 75, 100]  # exact multiple
    assert checkpoint_marks(110, 25) == [0.0, 25, 50, 75, 100, 110]
    assert checkpoint_marks(10, 25) == [0.0, 10]


def _straight_route():
    # ~ due-east line, 11 vertices
    coords = [(40.0, -100.0 + i * 0.2) for i in range(11)]
    durs = [600.0] * 10
    dist, time = build_cumulative(coords, durs)
    return coords, dist, time


def test_checkpoints_cover_route_and_eta_monotonic():
    coords, dist, time = _straight_route()
    cps = sample_checkpoints(coords, dist, time, 25, DEPART)
    assert cps[0].mile == 0 and cps[0].eta == DEPART
    assert cps[-1].mile == pytest.approx(dist[-1])
    etas = [c.eta for c in cps]
    assert etas == sorted(etas)
    assert cps[-1].lon == pytest.approx(coords[-1][1])


def test_truck_factor_scales_duration():
    coords, dist, time = _straight_route()
    a = sample_checkpoints(coords, dist, time, 25, DEPART, truck_factor=1.0)[-1]
    b = sample_checkpoints(coords, dist, time, 25, DEPART, truck_factor=1.5)[-1]
    assert (b.eta - DEPART).total_seconds() == pytest.approx((a.eta - DEPART).total_seconds() * 1.5)


def test_duplicate_vertices_do_not_crash():
    coords = [(40, -100), (40, -100), (40, -99), (40, -99)]
    dist, time = build_cumulative(coords, [10, 10, 10])
    cps = sample_checkpoints(coords, dist, time, 25, DEPART)
    assert len(cps) >= 2


def test_bad_inputs():
    with pytest.raises(ValueError):
        build_cumulative([(0, 0)], [])
    with pytest.raises(ValueError):
        build_cumulative([(0, 0), (1, 1)], [1, 2])


# ---- polyline simplification --------------------------------------------------------


def test_simplify_straight_line_collapses_to_endpoints():
    line = [(40.0, -105.0 + i * 0.001) for i in range(1000)]
    assert simplify_polyline(line, 0.0003) == [line[0], line[-1]]


def test_simplify_keeps_real_corners_and_endpoints():
    path = [(40.0, -105.0 + i * 0.01) for i in range(50)] + [(40.0 + i * 0.01, -104.51) for i in range(1, 50)]
    out = simplify_polyline(path, 0.0003)
    assert out[0] == path[0] and out[-1] == path[-1]
    assert (40.0, -104.51) in out or any(abs(c[1] + 104.51) < 0.011 and abs(c[0] - 40.0) < 0.011 for c in out)
    assert len(out) <= 5


def test_simplify_drops_noise_below_tolerance_but_keeps_bumps_above():
    small = [(40.0 + (0.0001 if i % 2 else 0.0), -105.0 + i * 0.001) for i in range(200)]
    assert len(simplify_polyline(small, 0.0003)) == 2
    big = [(40.0 + (0.01 if i == 100 else 0.0), -105.0 + i * 0.001) for i in range(200)]
    assert len(simplify_polyline(big, 0.0003)) >= 3


def test_simplify_short_inputs_unchanged():
    assert simplify_polyline([(1, 1)], 0.1) == [(1, 1)]
    assert simplify_polyline([(1, 1), (2, 2)], 0.1) == [(1, 1), (2, 2)]


def test_simplify_to_limit_enforces_vertex_cap():
    wiggle = [(40.0 + 0.05 * math.sin(i / 7.0), -105.0 + i * 0.0005) for i in range(3_000)]
    out = simplify_to_limit(wiggle, max_points=200)
    assert len(out) <= 200 and out[0] == wiggle[0] and out[-1] == wiggle[-1]


# ---- spec additions: route distance and arrival time ----


def test_route_distance_sums_segments():
    coords = [(40.0, -105.0), (40.0, -104.0), (40.0, -103.0)]
    d = route_distance_mi(coords)
    assert d == pytest.approx(haversine_mi(coords[0], coords[1]) * 2, rel=1e-6)
    assert 100 < d < 110                       # 2 degrees of longitude at 40N is ~105 miles
    assert route_distance_mi([(40, -105)]) == 0


def test_eta_at_applies_truck_factor():
    assert eta_at(DEPART, 3600, 1.0) == DEPART.replace(hour=9)
    assert eta_at(DEPART, 3600, 1.5) == DEPART.replace(hour=9, minute=30)


def test_arrival_time_at_checkpoint_matches_distance_fraction():
    coords, dist, time = _straight_route()          # 100 000 s of driving? no: 10 segments x 600 s
    cps = sample_checkpoints(coords, dist, time, dist[-1] / 2, DEPART, truck_factor=1.0)
    assert (cps[1].eta - DEPART).total_seconds() == pytest.approx(3000, rel=0.01)   # half of 6000 s
    assert (cps[-1].eta - DEPART).total_seconds() == pytest.approx(6000, rel=1e-6)
