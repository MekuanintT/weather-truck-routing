from datetime import timedelta

import pytest

from apps.services.analyzer import Services, analyze_trip
from apps.services.heatmap import build_heatmap
from .conftest import FakeDirections, FakeWeather, future, make_route

O, D = (40.0, -105.0), (40.0, -100.0)


def two_routes():
    a = make_route(40, -105, 40, -100, bulge=0.0, speed_mph=60, summary="Route via I-76")
    b = make_route(40, -105, 40, -100, bulge=1.5, speed_mph=60, summary="Route via I-80")
    return [a, b]


def mid_lat_weather(a_wind=0.0, b_rain=0.0):
    """Route A lies at lat 40.0, route B bulges to ~41.5 in the middle."""
    def fn(lat, lon, when):
        on_a = abs(lat - 40.0) < 0.35
        return (a_wind, 0.0, 0.0) if on_a else (0.0, b_rain, 0.0)
    return FakeWeather(fn)


def a_middle_weather(a_wind):
    """Bad wind only on the middle stretch of route A; both routes share their start and end."""
    def fn(lat, lon, when):
        in_a_middle = abs(lat - 40.0) < 0.2 and -103.5 < lon < -101.5
        return (a_wind, 0.0, 0.0) if in_a_middle else (0.0, 0.0, 0.0)
    return FakeWeather(fn)


def run(weight, weather, interval=25):
    svc = Services(FakeDirections(two_routes()), weather)
    return analyze_trip(O, D, future(), weight, interval, services=svc)


def test_payload_shape_and_eta_monotonic():
    res = run(20_000, FakeWeather(lambda *a: (5.0, 0.0, 0.0)))
    assert [r["id"] for r in res["routes"]] == ["A", "B"]
    r = res["routes"][0]
    assert r["label"] == "Route via I-76"
    assert r["geometry"]["type"] == "LineString"
    etas = [c["eta"] for c in r["checkpoints"]]
    assert etas == sorted(etas)
    assert r["checkpoints"][0]["mile"] == 0
    assert r["checkpoints"][-1]["mile"] == pytest.approx(r["summary"]["distance_mi"], abs=0.2)
    assert sum(r["summary"]["miles_by_level"].values()) == pytest.approx(
        r["summary"]["distance_mi"], abs=0.5)
    assert res["heatmap_points"]


def test_truck_factor_applied_to_durations():
    base = run(20_000, FakeWeather(lambda *a: (0, 0, 0)))
    svc = Services(FakeDirections(two_routes()), FakeWeather(lambda *a: (0, 0, 0)))
    slow = analyze_trip(O, D, future(), 20_000, 25, services=svc, truck_factor=2.3)
    ratio = slow["routes"][0]["summary"]["duration_s"] / base["routes"][0]["summary"]["duration_s"]
    assert ratio == pytest.approx(2.0, rel=0.01)


def test_weather_sampled_at_checkpoint_eta():
    seen = []

    def fn(lat, lon, when):
        seen.append(when)
        return (0, 0, 0)
    run(20_000, FakeWeather(fn))
    assert len({t for t in seen}) > 3          # different ETAs were used, not one time


def test_load_weight_flips_recommendation():
    # A: wind 40 mph (High for a light load, Severe above 40,000 lb). B: heavy rain (High) and longer.
    w = lambda: mid_lat_weather(a_wind=40.0, b_rain=0.4)  # noqa: E731
    light = run(10_000, w())
    heavy = run(45_000, w())
    assert light["recommended_route_id"] == "A"   # equal risk class, A has fewer High miles
    assert heavy["recommended_route_id"] == "B"   # A becomes Severe
    assert "Severe" in heavy["explanation"]
    a_heavy = heavy["routes"][0]["checkpoints"]
    assert any(c["escalated_by_load"] for c in a_heavy)


def test_no_travel_everywhere_flags_delay():
    res = run(20_000, FakeWeather(lambda *a: (60.0, 0.0, 0.0)))
    assert res["delay_or_avoid"] is True


def test_forecast_horizon_flag_and_warning():
    res = run(20_000, FakeWeather(lambda *a: None))
    assert res["warnings"]
    assert res["routes"][0]["summary"]["forecast_complete"] is False
    assert all(not c["forecast_available"] for c in res["routes"][0]["checkpoints"])
    assert res["routes"][0]["checkpoints"][0]["wind_mph"] is None


def test_single_route_warning():
    svc = Services(FakeDirections(two_routes()[:1]), FakeWeather(lambda *a: (0, 0, 0)))
    res = analyze_trip(O, D, future(), 20_000, 25, services=svc)
    assert len(res["routes"]) == 1 and any("distinct" in w for w in res["warnings"])


def test_interval_changes_checkpoint_count():
    c10 = run(20_000, FakeWeather(lambda *a: (0, 0, 0)), interval=10)["routes"][0]["checkpoints"]
    c50 = run(20_000, FakeWeather(lambda *a: (0, 0, 0)), interval=50)["routes"][0]["checkpoints"]
    assert len(c10) > len(c50)


def test_heatmap_shape_and_hourly_scores():
    dep = future()
    # wind rises with time: calm at hour 0, 60 mph (No Travel) from hour 10
    base = dep.replace(minute=0, second=0, microsecond=0)

    def fn(lat, lon, when):
        return (60.0 if when >= base + timedelta(hours=10) else 5.0, 0.0, 0.0)
    out = build_heatmap([(40.0, -102.0), (40.5, -101.0)], dep, 20_000, FakeWeather(fn))
    assert out["hours"] == list(range(49)) and len(out["times"]) == 49
    s = out["points"][0]["scores"]
    assert len(s) == 49 and s[0] == 0 and s[9] == 0 and s[10] == 4 and s[48] == 4


def test_geometry_is_simplified_for_transport_but_checkpoints_use_full_route():
    from apps.services.analyzer import MAX_GEOMETRY_POINTS
    dense = make_route(40, -105, 40, -100, bulge=0.8, n=20_000)
    svc = Services(FakeDirections([dense]), FakeWeather(lambda *a: (0, 0, 0)))
    res = analyze_trip(O, D, future(), 20_000, 25, services=svc)
    r = res["routes"][0]
    coords = r["geometry"]["coordinates"]
    assert len(coords) <= MAX_GEOMETRY_POINTS < len(dense.coords)
    # endpoints preserved (GeoJSON order is lon, lat), rounded to 5 decimals
    assert coords[0] == [round(dense.coords[0][1], 5), round(dense.coords[0][0], 5)]
    assert coords[-1] == [round(dense.coords[-1][1], 5), round(dense.coords[-1][0], 5)]
    # risk accounting is unaffected: checkpoints still cover the full distance
    assert r["checkpoints"][-1]["mile"] == pytest.approx(r["summary"]["distance_mi"], abs=0.2)


def test_summary_reports_severe_and_high_miles_and_status():
    res = run(45_000, a_middle_weather(40.0))   # wind 40 mph: Severe for a heavy load
    a, b = res["routes"]
    assert a["summary"]["severe_miles"] > 50 and a["summary"]["safety_status"] == "dangerous"
    assert b["summary"]["severe_miles"] == 0 and b["summary"]["safety_status"] == "clear"
    assert a["summary"]["severe_miles"] == a["summary"]["miles_by_level"]["severe"]
    assert res["recommended_route_id"] == "B"


def test_no_travel_route_flagged_and_never_recommended_over_safe_one():
    res = run(20_000, a_middle_weather(60.0))
    a, b = res["routes"]
    assert a["summary"]["has_no_travel"] and a["summary"]["safety_status"] == "no_travel"
    assert res["recommended_route_id"] == "B" and res["delay_or_avoid"] is False


def test_weather_units_reach_the_payload_unchanged():
    res = run(20_000, FakeWeather(lambda *a: (12.3, 0.045, 0.6)))
    c = res["routes"][0]["checkpoints"][1]
    assert (c["wind_mph"], c["rain_in_hr"], c["snow_in_hr"]) == (12.3, 0.045, 0.6)
    assert c["components"]["snow"] == "moderate"


def test_origin_and_destination_are_echoed_with_labels():
    svc = Services(FakeDirections(two_routes(), geocode_hits=[{"label": "Somewhere", "lat": 40.0, "lon": -105.0}]),
                   FakeWeather(lambda *a: (0, 0, 0)))
    res = analyze_trip((40.0, -105.0), (40.0, -100.0), future(), 20_000, 25, services=svc)
    assert res["origin"] == {"label": None, "lat": 40.0, "lon": -105.0}


# ---- audit regressions --------------------------------------------------------------
def test_route_without_forecast_is_unverified_not_safe_and_does_not_win():
    """Audit P3: route A has no weather data at all; B is verified calm but longer."""
    def wx(lat, lon, when):
        return None if abs(lat - 40.0) < 0.2 else (5.0, 0.0, 0.0)
    res = run(40_000, FakeWeather(wx))
    a, b = res["routes"]
    assert a["summary"]["safety_status"] == "unverified"
    assert a["summary"]["miles_by_level"]["low"] == 0
    assert a["summary"]["unknown_miles"] == pytest.approx(a["summary"]["distance_mi"], abs=0.5)
    assert all(c["level_name"] == "unknown" and c["level"] == -1 for c in a["checkpoints"])
    assert res["recommended_route_id"] == "B" and res["warnings"]


def test_partial_forecast_gap_is_reported_per_route():
    def wx(lat, lon, when):
        return None if lon > -102.0 else (5.0, 0.0, 0.0)
    res = run(20_000, FakeWeather(wx))
    s = res["routes"][0]["summary"]
    assert 0.3 * s["distance_mi"] < s["unknown_miles"] < 0.7 * s["distance_mi"]
    assert s["forecast_complete"] is False
    total = sum(s["miles_by_level"].values()) + s["unknown_miles"]
    assert total == pytest.approx(s["distance_mi"], abs=0.6)


def test_all_routes_severe_is_flagged_for_delay():
    res = run(25_000, FakeWeather(lambda *a: (50.0, 0.0, 0.0)))     # 45-54 mph, <=30k lb: Severe, not No Travel
    assert [r["summary"]["safety_status"] for r in res["routes"]] == ["dangerous", "dangerous"]
    assert res["delay_or_avoid"] is True and "Severe" in res["explanation"]


def test_heavy_rain_in_the_arrival_hour_is_not_averaged_with_the_dry_hour_before():
    """Audit P1 end to end: rain falls 10:00-11:00 UTC; a truck arriving at 10:05 must see it."""
    from apps.services.openmeteo import HourlySeries, key_for

    class SeriesWeather:
        def __init__(self, series): self.series = series
        def series_map(self, points): return {key_for(la, lo): self.series for la, lo in points}

    base = future(2).replace(minute=0, second=0, microsecond=0)
    n = 48
    start = base - timedelta(hours=2)
    rain = [0.0] * n
    rain[4] = 1.2                                   # stamp at base+2h: rain during (base+1h, base+2h]
    series = HourlySeries(start, [5.0] * n, rain, [0.0] * n)
    dep = base + timedelta(hours=1, minutes=5)      # first checkpoint (mile 0) departs inside that hour
    svc = Services(FakeDirections(two_routes()), SeriesWeather(series))
    res = analyze_trip(O, D, dep, 20_000, 25, services=svc)
    first = res["routes"][0]["checkpoints"][0]
    assert first["rain_in_hr"] == pytest.approx(1.2) and first["level_name"] == "no_travel"


def test_heatmap_hour_n_describes_the_hour_starting_at_n():
    from apps.services.heatmap import build_heatmap
    from apps.services.openmeteo import HourlySeries, key_for

    class SeriesWeather:
        def __init__(self, series): self.series = series
        def series_map(self, points): return {key_for(la, lo): self.series for la, lo in points}

    dep = future(3)
    base = dep.replace(minute=0, second=0, microsecond=0)
    n = 60
    start = base - timedelta(hours=3)
    rain = [0.0] * n
    rain[3 + 6] = 1.2                               # rain during (base+5h, base+6h] -> heatmap hour 5
    series = HourlySeries(start, [5.0] * n, rain, [0.0] * n)
    out = build_heatmap([(40.0, -102.0)], dep, 20_000, SeriesWeather(series))
    s = out["points"][0]["scores"]
    assert s[5] == 4 and s[4] == 0 and s[6] == 0
    assert s[48] is not None and len(s) == 49


def test_heatmap_marks_hours_beyond_the_forecast_as_unknown_not_safe():
    from apps.services.heatmap import build_heatmap
    from apps.services.openmeteo import HourlySeries, key_for

    class SeriesWeather:
        def series_map(self, points):
            dep_base = DEP.replace(minute=0, second=0, microsecond=0)
            return {key_for(la, lo): HourlySeries(dep_base, [5.0] * 10, [0.0] * 10, [0.0] * 10) for la, lo in points}
    DEP = future(2)
    s = build_heatmap([(40.0, -102.0)], DEP, 20_000, SeriesWeather())["points"][0]["scores"]
    assert s[0] == 0 and s[-1] is None
