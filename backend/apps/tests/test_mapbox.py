import httpx
import pytest

from apps.domain.geometry import offset_waypoint, route_overlap
from apps.services.errors import ConfigError, NoRouteError, UpstreamError
from apps.services.mapbox import MapboxClient
from apps.services import http as http_module
from apps.services import mapbox as mapbox_module

O, D = (40.0, -105.0), (40.0, -100.0)


def _geojson_route(points, n=30):
    coords = []
    for (la0, lo0), (la1, lo1) in zip(points, points[1:]):
        for i in range(n):
            t = i / n
            coords.append([lo0 + t * (lo1 - lo0), la0 + t * (la1 - la0)])
    coords.append([points[-1][1], points[-1][0]])
    return {"geometry": {"type": "LineString", "coordinates": coords},
            "distance": 400_000.0, "duration": 14_400.0,
            "legs": [{"summary": "I-76 E",
                      "annotation": {"duration": [14_400.0 / (len(coords) - 1)] * (len(coords) - 1)}}]}


def client_for(handler):
    return MapboxClient("tok", http=httpx.Client(transport=httpx.MockTransport(handler)))


def test_requires_token():
    with pytest.raises(ConfigError):
        MapboxClient("")


def test_three_routes_no_fallback():
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(200, json={"code": "Ok", "routes": [
            _geojson_route([O, (40.0, -102.0), D]),
            _geojson_route([O, (41.0, -102.0), D]),
            _geojson_route([O, (42.0, -102.0), D])]})
    routes = client_for(handler).directions(O, D)
    assert len(routes) == 3 and len(calls) == 1
    assert routes[0].summary == "I-76 E"
    assert routes[0].distance_mi == pytest.approx(248.5, abs=0.5)
    assert len(routes[0].seg_durations_s) == len(routes[0].coords) - 1


def test_fallback_adds_distinct_via_routes():
    def handler(req):
        stops = req.url.path.rsplit("/", 1)[-1].split(";")
        if len(stops) == 2:
            return httpx.Response(200, json={"code": "Ok", "routes": [_geojson_route([O, D])]})
        via_lon, via_lat = map(float, stops[1].split(","))
        return httpx.Response(200, json={"code": "Ok", "routes": [
            _geojson_route([O, (via_lat, via_lon), D])]})
    routes = client_for(handler).directions(O, D)
    assert len(routes) == 3
    for i in range(3):
        for j in range(i + 1, 3):
            assert route_overlap(routes[i].coords, routes[j].coords) <= 0.9


def test_fallback_discards_duplicate_geometry():
    def handler(req):
        return httpx.Response(200, json={"code": "Ok", "routes": [_geojson_route([O, D])]})
    assert len(client_for(handler).directions(O, D)) == 1


def test_error_mapping():
    with pytest.raises(NoRouteError):
        client_for(lambda r: httpx.Response(200, json={"code": "NoRoute", "routes": []})).directions(O, D)
    with pytest.raises(ConfigError):
        client_for(lambda r: httpx.Response(401, json={"message": "Not Authorized"})).directions(O, D)
    with pytest.raises(UpstreamError):
        client_for(lambda r: httpx.Response(503, text="down")).directions(O, D)


def test_missing_annotations_fall_back_to_proportional_time():
    r = _geojson_route([O, D])
    r["legs"][0]["annotation"] = {}
    parsed = MapboxClient._parse_route(r)
    assert sum(parsed.seg_durations_s) == pytest.approx(14_400.0)


def test_geocode():
    def handler(req):
        return httpx.Response(200, json={"features": [
            {"place_name": "Denver, Colorado", "center": [-104.99, 39.74]}]})
    assert client_for(handler).geocode("denver") == [
        {"label": "Denver, Colorado", "lon": -104.99, "lat": 39.74}]


def test_overlap_and_waypoint_helpers():
    same = [(40.0, -105.0 + i * 0.1) for i in range(50)]
    far = [(42.0, -105.0 + i * 0.1) for i in range(50)]
    assert route_overlap(same, same) == 1.0
    assert route_overlap(same, far) == 0.0
    a, b = offset_waypoint(O, D, 0.15, 1), offset_waypoint(O, D, 0.15, -1)
    assert a[0] > 40.0 > b[0]                       # opposite sides of an east-west line
    assert a[1] == pytest.approx(-102.5, abs=0.01)  # centred on the midpoint


def test_geocode_with_unexpected_response_shape_is_an_upstream_error():
    def handler(req):
        return httpx.Response(200, json={"features": [{"text": "Denver"}]})   # no place_name / center
    with pytest.raises(UpstreamError):
        client_for(handler).geocode("denver")


# ---- alternatives: duplicates, detours, budget, retries, 403 (audit P5/P6/P8/P9) ---------------


@pytest.fixture
def no_sleep(monkeypatch):
    monkeypatch.setattr(http_module.time, "sleep", lambda s: None)


def _with_size(points, dist_m=400_000.0, dur=14_400.0):
    r = _geojson_route(points)
    r["distance"], r["duration"] = dist_m, dur
    n = len(r["geometry"]["coordinates"]) - 1
    r["legs"][0]["annotation"]["duration"] = [dur / n] * n
    return r


def test_near_identical_provider_alternatives_are_not_shown_as_independent_routes():
    def handler(req):
        return httpx.Response(200, json={"code": "Ok", "routes": [
            _geojson_route([O, (40.0, -102.5), D]),
            _geojson_route([O, (40.01, -102.5), D]),      # ~1 km away: same road
            _geojson_route([O, (40.02, -102.5), D])]})
    assert len(client_for(handler).directions(O, D)) == 1


def test_genuinely_different_provider_alternatives_are_kept():
    def handler(req):
        return httpx.Response(200, json={"code": "Ok", "routes": [
            _geojson_route([O, (40.0, -102.5), D]),
            _geojson_route([O, (41.5, -102.5), D]),
            _geojson_route([O, (38.5, -102.5), D])]})
    assert len(client_for(handler).directions(O, D)) == 3


def test_fallback_route_with_an_absurd_detour_is_rejected():
    def handler(req):
        stops = req.url.path.rsplit("/", 1)[-1].split(";")
        if len(stops) == 2:
            return httpx.Response(200, json={"code": "Ok", "routes": [_geojson_route([O, D])]})
        via_lon, via_lat = map(float, stops[1].split(","))
        return httpx.Response(200, json={"code": "Ok", "routes": [
            _with_size([O, (via_lat, via_lon), D], dist_m=1_500_000.0, dur=60_000.0)]})   # 3.75x longer
    routes = client_for(handler).directions(O, D)
    assert len(routes) == 1


def test_fallback_route_within_the_detour_limit_is_accepted():
    def handler(req):
        stops = req.url.path.rsplit("/", 1)[-1].split(";")
        if len(stops) == 2:
            return httpx.Response(200, json={"code": "Ok", "routes": [_geojson_route([O, D])]})
        via_lon, via_lat = map(float, stops[1].split(","))
        return httpx.Response(200, json={"code": "Ok", "routes": [
            _with_size([O, (via_lat, via_lon), D], dist_m=480_000.0, dur=17_000.0)]})     # 1.2x
    assert len(client_for(handler).directions(O, D)) == 3


def test_fallback_stops_when_the_time_budget_is_spent(monkeypatch):
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(200, json={"code": "Ok", "routes": [_geojson_route([O, D])]})
    clock = iter([0.0] + [999.0] * 20)                       # first reading starts the clock, the next is far later
    monkeypatch.setattr(mapbox_module.time, "monotonic", lambda: next(clock))
    routes = client_for(handler).directions(O, D)
    assert len(routes) == 1 and len(calls) == 1              # no fallback request was made


def test_a_failing_fallback_waypoint_does_not_fail_the_whole_request():
    def handler(req):
        stops = req.url.path.rsplit("/", 1)[-1].split(";")
        if len(stops) == 2:
            return httpx.Response(200, json={"code": "Ok", "routes": [_geojson_route([O, D])]})
        return httpx.Response(200, json={"code": "NoRoute", "routes": []})
    assert len(client_for(handler).directions(O, D)) == 1


def test_a_transient_failure_is_retried_once(no_sleep):
    calls = []

    def handler(req):
        calls.append(req)
        if len(calls) == 1:
            raise httpx.ReadTimeout("slow")
        return httpx.Response(200, json={"features": [{"place_name": "Denver", "center": [-104.99, 39.74]}]})
    assert client_for(handler).geocode("denver")[0]["label"] == "Denver" and len(calls) == 2


def test_persistent_timeouts_become_a_clear_upstream_error(no_sleep):
    def handler(req):
        raise httpx.ConnectTimeout("no route to host")
    with pytest.raises(UpstreamError, match="Could not reach Mapbox"):
        client_for(handler).directions(O, D)


def test_403_is_a_configuration_problem_not_a_generic_failure():
    with pytest.raises(ConfigError, match="scopes"):
        client_for(lambda r: httpx.Response(403, json={"message": "Forbidden"})).geocode("denver")


def test_429_is_reported_as_a_rate_limit_and_not_retried(no_sleep):
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(429, json={"message": "Too many requests"})
    with pytest.raises(UpstreamError, match="rate limit"):
        client_for(handler).geocode("denver")
    assert len(calls) == 1
