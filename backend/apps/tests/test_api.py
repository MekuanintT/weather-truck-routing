from datetime import timedelta

import pytest
from rest_framework.test import APIClient

from apps.services.analyzer import Services
from apps.services.errors import NoRouteError, UpstreamError
from .conftest import FakeDirections, FakeWeather, future, make_route


@pytest.fixture
def client(monkeypatch):
    routes = [make_route(40, -105, 40, -100), make_route(40, -105, 40, -100, bulge=1.5)]
    svc = Services(FakeDirections(routes), FakeWeather(lambda *a: (5.0, 0.0, 0.0)))
    monkeypatch.setattr("apps.api.views.get_services", lambda: svc)
    return APIClient()


def payload(**over):
    body = {"origin": {"lat": 40.0, "lon": -105.0}, "destination": {"lat": 40.0, "lon": -100.0},
            "departure_time": future().isoformat(), "load_weight": 42000, "checkpoint_interval": 25}
    body.update(over)
    return body


def test_health(client):
    assert client.get("/api/health/").json() == {"status": "ok"}


def test_analyze_ok(client):
    r = client.post("/api/analyze/", payload(), format="json")
    assert r.status_code == 200
    d = r.json()
    assert d["recommended_route_id"] in ("A", "B") and len(d["routes"]) == 2
    assert d["routes"][0]["checkpoints"][0]["level_name"] == "low"


@pytest.mark.parametrize("over", [
    {"load_weight": 0}, {"load_weight": 999_999}, {"checkpoint_interval": 30},
    {"departure_time": (future() - timedelta(days=2)).isoformat()},
    {"departure_time": (future() + timedelta(days=9)).isoformat()},
    {"departure_time": "not-a-date"},
    {"origin": 12345}, {"origin": "x"}, {"origin": ""},
    {"origin": {"lat": 120, "lon": 0}},
    {"destination": {"lat": 40.0, "lon": -105.0}},
])
def test_analyze_validation_errors(client, over):
    r = client.post("/api/analyze/", payload(**over), format="json")
    assert r.status_code == 400 and r.json()["error"] == "Invalid request"


def test_interval_defaults_to_25(client):
    body = payload()
    del body["checkpoint_interval"]
    assert client.post("/api/analyze/", body, format="json").status_code == 200


@pytest.mark.parametrize("exc,code", [(UpstreamError("Mapbox down"), 502),
                                      (NoRouteError("No route"), 422)])
def test_service_errors_map_to_status(monkeypatch, exc, code):
    class Boom:
        def directions(self, *a):
            raise exc
    svc = Services(Boom(), FakeWeather(lambda *a: (0, 0, 0)))
    monkeypatch.setattr("apps.api.views.get_services", lambda: svc)
    r = APIClient().post("/api/analyze/", payload(), format="json")
    assert r.status_code == code and r.json()["error"] == str(exc)


def test_heatmap_endpoint(client):
    body = {"points": [{"lat": 40, "lon": -102}, {"lat": 40.5, "lon": -101}],
            "departure_time": future().isoformat(), "load_weight": 30000}
    r = client.post("/api/heatmap/", body, format="json")
    assert r.status_code == 200
    d = r.json()
    assert len(d["points"]) == 2 and len(d["points"][0]["scores"]) == 49


def test_heatmap_rejects_too_many_points(client):
    pts = [{"lat": 40 + i * 0.001, "lon": -100} for i in range(401)]
    r = client.post("/api/heatmap/", {"points": pts, "departure_time": future().isoformat(),
                                      "load_weight": 1000}, format="json")
    assert r.status_code == 400


def test_geocode(client):
    assert client.get("/api/geocode/?q=denver").json()["results"][0]["label"].startswith("Denver")
    assert client.get("/api/geocode/?q=d").status_code == 400


def test_responses_are_gzip_compressed(client):
    r = client.post("/api/analyze/", payload(), format="json", HTTP_ACCEPT_ENCODING="gzip")
    assert r.status_code == 200 and r["Content-Encoding"] == "gzip"


def test_place_names_are_geocoded_by_the_backend(monkeypatch):
    routes = [make_route(40, -105, 40, -100)]
    fake = FakeDirections(routes, geocode_hits={
        "Addis Ababa, Ethiopia": [{"label": "Addis Ababa, Ethiopia", "lat": 9.03, "lon": 38.74}],
        "Bahir Dar, Ethiopia": [{"label": "Bahir Dar, Amhara, Ethiopia", "lat": 11.59, "lon": 37.39}]})
    svc = Services(fake, FakeWeather(lambda *a: (5.0, 0.0, 0.0)))
    monkeypatch.setattr("apps.api.views.get_services", lambda: svc)
    body = payload(origin="Addis Ababa, Ethiopia", destination="Bahir Dar, Ethiopia")
    r = APIClient().post("/api/analyze/", body, format="json")
    assert r.status_code == 200
    assert fake.geocode_queries == ["Addis Ababa, Ethiopia", "Bahir Dar, Ethiopia"]
    assert r.json()["origin"]["label"] == "Addis Ababa, Ethiopia"
    assert r.json()["destination"] == {"label": "Bahir Dar, Amhara, Ethiopia", "lat": 11.59, "lon": 37.39}


def test_unknown_place_is_a_422_with_a_helpful_message(monkeypatch):
    svc = Services(FakeDirections([], geocode_hits=[]), FakeWeather(lambda *a: (0, 0, 0)))
    monkeypatch.setattr("apps.api.views.get_services", lambda: svc)
    r = APIClient().post("/api/analyze/", payload(origin="Nowhereville"), format="json")
    assert r.status_code == 422 and "Nowhereville" in r.json()["error"]


def test_same_resolved_place_is_a_400(monkeypatch):
    fake = FakeDirections([make_route(40, -105, 40, -100)],
                          geocode_hits=[{"label": "Denver", "lat": 39.74, "lon": -104.99}])
    monkeypatch.setattr("apps.api.views.get_services",
                        lambda: Services(fake, FakeWeather(lambda *a: (0, 0, 0))))
    r = APIClient().post("/api/analyze/", payload(origin="Denver", destination="Denver, CO"), format="json")
    assert r.status_code == 400 and "too close" in r.json()["error"]


def test_complete_analysis_response_contract(client):
    d = client.post("/api/analyze/", payload(), format="json").json()
    for key in ("origin", "destination", "recommended_route_id", "ranked_route_ids", "explanation",
                "delay_or_avoid", "warnings", "settings", "routes", "heatmap_points"):
        assert key in d
    r = d["routes"][0]
    for key in ("distance_mi", "duration_s", "eta", "miles_by_level", "severe_miles", "high_miles",
                "avg_risk", "safety_status", "has_no_travel", "forecast_complete"):
        assert key in r["summary"]
    c = r["checkpoints"][0]
    for key in ("mile", "lat", "lon", "eta", "wind_mph", "rain_in_hr", "snow_in_hr", "level",
                "level_name", "components", "escalated_by_load", "forecast_available"):
        assert key in c
    assert r["summary"]["safety_status"] == "clear"


def test_rules_endpoint_documents_thresholds(client):
    d = client.get("/api/rules/").json()
    wind = next(c for c in d["conditions"] if c["key"] == "wind")
    assert wind["bands"] == ["under 25", "25–34", "35–44", "45–54", "55 or more"]
    rain = next(c for c in d["conditions"] if c["key"] == "rain")
    assert rain["bands"] == ["under 0.10", "0.10–0.25", "0.25–0.50", "0.50–1.00", "over 1.00"]
    snow = next(c for c in d["conditions"] if c["key"] == "snow")
    assert snow["bands"] == ["under 0.5", "0.5–1.0", "1.0–2.0", "2.0–3.0", "over 3.0"]
    assert len(d["load_rules"]) == 3 and "worst" in d["combination"]


class _Exploding:
    def directions(self, *a):
        raise KeyError("place_name")

    def geocode(self, *a, **k):
        raise KeyError("place_name")


def _boom(monkeypatch):
    svc = Services(_Exploding(), FakeWeather(lambda *a: (0, 0, 0)))
    monkeypatch.setattr("apps.api.views.get_services", lambda: svc)


def test_unexpected_errors_return_json_without_leaking_details_in_production(monkeypatch, settings):
    settings.DEBUG = False
    _boom(monkeypatch)
    r = APIClient().get("/api/geocode/?q=addis")
    assert r.status_code == 500 and r["Content-Type"].startswith("application/json")
    assert r.json() == {"error": "Unexpected server error."}


def test_unexpected_errors_name_the_cause_in_development(monkeypatch, settings):
    settings.DEBUG = True
    _boom(monkeypatch)
    r = APIClient().post("/api/analyze/", payload(), format="json")
    assert r.status_code == 500 and "KeyError" in r.json()["error"]


def test_api_keeps_working_when_the_cache_backend_is_down(client, monkeypatch):
    """Redis configured but not running used to turn every request into a 500."""
    class BrokenCache:
        def get(self, *a, **k):
            raise ConnectionError("Error 10061 connecting to localhost:6379")
        set = incr = get

    from apps.api.throttling import ResilientAnonRateThrottle
    monkeypatch.setattr(ResilientAnonRateThrottle, "cache", BrokenCache())
    assert client.get("/api/rules/").status_code == 200
    assert client.get("/api/geocode/?q=denver").status_code == 200


def test_rules_endpoint_serves_the_ranking_order(client):
    d = client.get("/api/rules/").json()
    assert len(d["ranking"]) == 6 and d["ranking"][0].startswith("Fewest No Travel")
    assert "no forecast" in d["ranking"][4]
