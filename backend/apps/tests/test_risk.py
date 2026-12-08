import pytest
from apps.domain.risk import Risk, assess, classify_wind, classify_rain, classify_snow
from apps.domain.models import WeatherCondition
from apps.domain.risk import assess_weather, severity_score

L, M, H, S, N = Risk.LOW, Risk.MODERATE, Risk.HIGH, Risk.SEVERE, Risk.NO_TRAVEL


@pytest.mark.parametrize("mph,expected", [
    (0, L), (24.9, L), (25, M), (34.9, M), (35, H), (44.9, H),
    (45, S), (54.9, S), (55, N), (80, N)])
def test_wind_bands(mph, expected):
    assert classify_wind(mph) == expected


@pytest.mark.parametrize("v,expected", [
    (0, L), (0.099, L), (0.10, M), (0.25, M), (0.26, H), (0.50, H),
    (0.51, S), (1.00, S), (1.01, N)])
def test_rain_bands(v, expected):
    assert classify_rain(v) == expected


@pytest.mark.parametrize("v,expected", [
    (0, L), (0.49, L), (0.5, M), (1.0, M), (1.1, H), (2.0, H),
    (2.5, S), (3.0, S), (3.01, N)])
def test_snow_bands(v, expected):
    assert classify_snow(v) == expected


def test_worst_component_wins():
    r = assess(wind=10, rain=0.3, snow=2.5, weight_lb=10_000)
    assert r["level"] == S
    assert r["components"]["rain"] == H and r["components"]["snow"] == S
    assert not r["escalated_by_load"]


def test_wind_55_no_travel_any_load():
    assert assess(55, 0, 0, 1)["level"] == N


@pytest.mark.parametrize("weight,expected,escalated", [
    (30_000, S, False), (30_001, N, True)])
def test_wind_45_54_load_rule(weight, expected, escalated):
    r = assess(50, 0, 0, weight)
    assert r["level"] == expected
    assert r["escalated_by_load"] is escalated


@pytest.mark.parametrize("weight,expected,escalated", [
    (40_000, H, False), (40_001, S, True)])
def test_wind_35_44_load_rule(weight, expected, escalated):
    r = assess(40, 0, 0, weight)
    assert r["level"] == expected
    assert r["escalated_by_load"] is escalated


def test_load_rule_never_downgrades():
    # snow already No Travel; 35-44 wind rule must not lower it
    assert assess(40, 0, 5, 50_000)["level"] == N


def test_calm_weather_is_low():
    r = assess(5, 0, 0, 80_000)
    assert r["level"] == L


# ---- spec additions: WeatherCondition, severity score ----


def test_assess_weather_matches_assess():
    w = WeatherCondition(wind_mph=40, rain_in_hr=0.3, snow_in_hr=0)
    assert assess_weather(w, 45_000)["level"] == assess(40, 0.3, 0, 45_000)["level"] == S


def test_severity_score_is_ordinal():
    assert [severity_score(x) for x in (L, M, H, S, N)] == [0, 1, 2, 3, 4]


def test_multiple_conditions_combine_to_the_worst_one():
    # wind Moderate, rain Severe, snow Low -> Severe
    assert assess(30, 0.75, 0.1, 10_000)["level"] == S
    # all three High -> High (no stacking up)
    assert assess(40, 0.4, 1.5, 10_000)["level"] == H
