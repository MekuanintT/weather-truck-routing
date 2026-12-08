"""Open-Meteo client: units, hour-sum semantics, unknown values, batching, caching, failures."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from apps.domain.risk import Risk, classify_rain, classify_snow, classify_wind
from apps.services import http as http_module
from apps.services.errors import UpstreamError
from apps.services.openmeteo import (FORECAST_DAYS, HourlySeries, OpenMeteoClient, key_for,
                                     parse_location)

START = datetime(2026, 12, 6, tzinfo=timezone.utc)
MPH = {"time": "iso8601", "wind_speed_10m": "mp/h", "rain": "inch", "showers": "inch", "snowfall": "inch"}


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(http_module.time, "sleep", lambda s: None)


def _loc(n=168, units=None, wind=None, rain=None, showers=None, snow=None):
    """A realistic Open-Meteo location object (shape per the official API response)."""
    times = [(START + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M") for h in range(n)]
    return {"latitude": 39.74, "longitude": -104.99, "utc_offset_seconds": 0, "timezone": "GMT",
            "hourly_units": units or MPH,
            "hourly": {"time": times,
                       "wind_speed_10m": wind if wind is not None else [10.0 + h for h in range(n)],
                       "rain": rain if rain is not None else [0.05] * n,
                       "showers": showers if showers is not None else [0.10] * n,
                       "snowfall": snow if snow is not None else [0.0] * n}}


def make_client(calls, builder=None):
    def handler(request: httpx.Request):
        calls.append(request)
        n = len(request.url.params["latitude"].split(","))
        body = builder() if builder else _loc()
        return httpx.Response(200, json=body if n == 1 else [body for _ in range(n)])
    return OpenMeteoClient(http=httpx.Client(transport=httpx.MockTransport(handler)), ttl=60)


# ------------------------------------------------------------------ request + parsing
def test_parse_and_units_requested():
    calls = []
    smap = make_client(calls).series_map([(39.74, -104.99)])
    p = calls[0].url.params
    assert p["wind_speed_unit"] == "mph" and p["precipitation_unit"] == "inch"
    assert p["timezone"] == "UTC" and p["forecast_days"] == str(FORECAST_DAYS)
    assert p["hourly"] == "wind_speed_10m,rain,showers,snowfall"
    s = smap[key_for(39.74, -104.99)]
    assert s.start == START and len(s.wind) == 168
    assert s.rain[0] == pytest.approx(0.15)       # rain 0.05 + showers 0.10, counted once each
    assert s.snow[0] == 0.0


# ------------------------------------------------------------------ unit conversion
def test_metric_responses_are_converted_to_mph_and_inches():
    units = {"time": "iso8601", "wind_speed_10m": "km/h", "rain": "mm", "showers": "mm", "snowfall": "cm"}
    s = parse_location(_loc(24, units, wind=[80.0] * 24, rain=[1.27] * 24, showers=[1.27] * 24, snow=[5.08] * 24))
    assert s.wind[0] == pytest.approx(49.71, abs=0.01)       # 80 km/h
    assert s.rain[0] == pytest.approx(0.10, abs=1e-6)        # (1.27 + 1.27) mm = 2.54 mm = 0.10 in
    assert s.snow[0] == pytest.approx(2.0, abs=1e-6)         # 5.08 cm = 2.00 in
    # ...and the converted values land on the intended risk bands
    assert classify_wind(s.wind[0]) == Risk.SEVERE
    assert classify_rain(s.rain[0]) == Risk.MODERATE
    assert classify_snow(s.snow[0]) == Risk.HIGH


def test_unconverted_values_would_have_been_misclassified():
    """Guard for the original bug class: comparing metric values with imperial thresholds."""
    assert classify_wind(49.71 / 0.621371) == Risk.NO_TRAVEL   # 80 read as mph -> No Travel
    assert classify_wind(49.71) == Risk.SEVERE                 # 80 km/h is really 49.7 mph


def test_metres_per_second_and_knots():
    for unit, value, mph in (("m/s", 10.0, 22.37), ("kn", 20.0, 23.02)):
        units = {**MPH, "wind_speed_10m": unit}
        assert parse_location(_loc(24, units, wind=[value] * 24)).wind[0] == pytest.approx(mph, abs=0.01)


def test_unknown_or_missing_units_are_errors_not_guesses():
    with pytest.raises(UpstreamError, match="unsupported unit"):
        parse_location(_loc(24, {**MPH, "snowfall": "furlongs"}))
    bad = _loc(24)
    del bad["hourly_units"]
    with pytest.raises(UpstreamError, match="units"):
        parse_location(bad)


# ------------------------------------------------------------------ hour-sum semantics
def _series(rain_at_stamp_h=None, rain_value=1.2, wind=10.0):
    rain = [0.0] * 48
    if rain_at_stamp_h is not None:
        rain[rain_at_stamp_h] = rain_value
    return HourlySeries(START, [wind] * 48, rain, [0.0] * 48)


@pytest.mark.parametrize("minutes_after_10", [5, 30, 55])
def test_rain_uses_the_hour_that_contains_the_eta(minutes_after_10):
    """Stamp 11:00 holds rain that fell 10:00-11:00 (1.2 in/hr = No Travel).

    Any ETA inside that hour must see 1.2, not a blend with the dry hour before it.
    """
    s = _series(rain_at_stamp_h=11, rain_value=1.2)
    _, rain, _ = s.value_at(START + timedelta(hours=10, minutes=minutes_after_10))
    assert rain == pytest.approx(1.2)
    assert classify_rain(rain) == Risk.NO_TRAVEL


def test_rain_hour_boundaries():
    s = _series(rain_at_stamp_h=11, rain_value=1.2)
    assert s.value_at(START + timedelta(hours=11))[1] == pytest.approx(1.2)    # exactly 11:00 -> hour ending 11:00
    assert s.value_at(START + timedelta(hours=11, minutes=1))[1] == 0.0        # 11:01 -> hour 11:00-12:00
    assert s.value_at(START + timedelta(hours=10))[1] == 0.0                   # exactly 10:00 -> hour ending 10:00


def test_wind_is_interpolated_but_rain_is_not():
    s = HourlySeries(START, [10.0, 20.0, 30.0], [0.0, 0.4, 0.8], [0.0, 0.0, 0.0])
    wind, rain, _ = s.value_at(START + timedelta(minutes=30))
    assert wind == pytest.approx(15.0)       # instant value: linear
    assert rain == pytest.approx(0.4)        # hour sum: the hour 00:00-01:00, not 0.2


def test_interpolation_and_horizon():
    s = make_client([]).series_map([(40, -100)])[key_for(40, -100)]
    assert s.value_at(START + timedelta(hours=2, minutes=30))[0] == pytest.approx(12.5)
    assert s.value_at(START + timedelta(hours=167)) is not None
    assert s.value_at(START + timedelta(hours=200)) is None             # beyond the horizon: unknown
    assert s.value_at(START - timedelta(hours=1))[0] == pytest.approx(10.0)   # clamped to the first stamp


# ------------------------------------------------------------------ unknown values
def test_missing_values_are_unknown_never_zero():
    s = parse_location(_loc(24, snow=[None] * 24))
    assert s.snow[0] is None
    assert s.value_at(START + timedelta(hours=5)) is None


@pytest.mark.parametrize("field", ["wind", "rain", "showers", "snow"])
def test_any_missing_variable_makes_that_hour_unknown(field):
    n = 24
    kwargs = {field: [None if h == 5 else 1.0 for h in range(n)]}
    s = parse_location(_loc(n, **kwargs))
    assert s.value_at(START + timedelta(hours=5)) is None
    assert s.value_at(START + timedelta(hours=8)) is not None      # neighbouring hours are still fine


def test_gapped_series_is_rejected():
    loc = _loc(24)
    del loc["hourly"]["time"][3]
    for k in ("wind_speed_10m", "rain", "showers", "snowfall"):
        del loc["hourly"][k][3]
    with pytest.raises(UpstreamError, match="non-hourly"):
        parse_location(loc)


def test_series_survives_a_cache_round_trip_with_nulls():
    s = parse_location(_loc(24, snow=[None] + [0.0] * 23))
    again = HourlySeries.from_dict(s.to_dict())
    assert again.snow[0] is None and again.value_at(START + timedelta(hours=5)) is not None


# ------------------------------------------------------------------ batching + cache
def test_batches_of_50_and_cache_hits():
    calls = []
    client = make_client(calls)
    pts = [(30 + i * 0.1, -100.0) for i in range(120)]
    smap = client.series_map(pts)
    assert len(smap) == 120 and len(calls) == 3          # 50 + 50 + 20
    client.series_map(pts)
    assert len(calls) == 3                               # fully served from cache


def test_nearby_points_share_a_cell():
    calls = []
    client = make_client(calls)
    smap = client.series_map([(40.01, -100.02), (40.04, -99.98)])
    assert len(smap) == 1 and len(calls) == 1


class BrokenCache:
    """Behaves like a Redis cache whose server is down."""
    def get_many(self, *a, **k):
        raise ConnectionError("Error 10061 connecting to localhost:6379")

    def set_many(self, *a, **k):
        raise ConnectionError("Error 10061 connecting to localhost:6379")


def test_weather_still_loads_when_the_cache_backend_is_down():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=_loc())
    client = OpenMeteoClient(http=httpx.Client(transport=httpx.MockTransport(handler)),
                             cache=BrokenCache(), ttl=60)
    smap = client.series_map([(40, -100)])
    assert key_for(40, -100) in smap and len(calls) == 1


# ------------------------------------------------------------------ failures
def _client(handler):
    return OpenMeteoClient(http=httpx.Client(transport=httpx.MockTransport(handler)))


def test_upstream_errors_become_upstream_error():
    with pytest.raises(UpstreamError):
        _client(lambda r: httpx.Response(500, text="nope")).series_map([(40, -100)])
    with pytest.raises(UpstreamError):
        _client(lambda r: httpx.Response(200, json={"hourly": {"time": ["2026-12-06T00:00"]}})).series_map([(41, -100)])
    with pytest.raises(UpstreamError):
        _client(lambda r: httpx.Response(200, text="<html>")).series_map([(42, -100)])


def test_rate_limit_is_retried_then_reported_readably():
    calls = []

    def handler(r):
        calls.append(r)
        return httpx.Response(429, json={"reason": "Too many requests"})
    with pytest.raises(UpstreamError, match="rate limit"):
        _client(handler).series_map([(40, -100)])
    assert len(calls) == 3      # first try + 2 retries


def test_rate_limit_that_clears_is_recovered_from():
    calls = []

    def handler(r):
        calls.append(r)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "1"}, json={"reason": "Too many requests"})
        return httpx.Response(200, json=_loc())
    smap = _client(handler).series_map([(40, -100)])
    assert len(calls) == 2 and key_for(40, -100) in smap


def test_transient_failures_are_retried_once():
    calls = []

    def handler(r):
        calls.append(r)
        if len(calls) == 1:
            raise httpx.ConnectTimeout("timed out")
        return httpx.Response(200, json=_loc())
    assert key_for(40, -100) in _client(handler).series_map([(40, -100)])
    assert len(calls) == 2

    calls.clear()

    def always_503(r):
        calls.append(r)
        return httpx.Response(503, text="busy")
    with pytest.raises(UpstreamError):
        _client(always_503).series_map([(41, -100)])
    assert len(calls) == 2
