"""Weather risk classification and load rules.

Band-edge conventions (documented assumptions):
  * Wind bands are lower-inclusive:   25 mph -> Moderate, 55 mph -> No Travel.
  * Rain/snow bands are upper-inclusive because the spec says "> 1.00" and
    "> 3.0" for No Travel: 1.00 in/hr rain is Severe, 1.01 is No Travel.
    The lower edge stays "< 0.10" / "< 0.5" for Low.
"""
from __future__ import annotations

from enum import IntEnum
from typing import Dict, Tuple

from .models import WeatherCondition


class Risk(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4


UNKNOWN_LEVEL = -1   # a checkpoint with no forecast: never treated as any real risk level

WIND_CUTS = (25.0, 35.0, 45.0, 55.0)   # mph
RAIN_CUTS = (0.10, 0.25, 0.50, 1.00)   # in/hr
SNOW_CUTS = (0.5, 1.0, 2.0, 3.0)       # in/hr

HEAVY_LOAD_WIND_45_LB = 30_000
HEAVY_LOAD_WIND_35_LB = 40_000


def _classify(value: float, cuts: Tuple[float, ...], inclusive_upper: bool) -> Risk:
    if value < cuts[0]:
        return Risk.LOW
    for level in (Risk.MODERATE, Risk.HIGH, Risk.SEVERE):
        edge = cuts[int(level)]
        if (value <= edge) if inclusive_upper else (value < edge):
            return level
    return Risk.NO_TRAVEL


def classify_wind(mph: float) -> Risk:
    return _classify(mph, WIND_CUTS, inclusive_upper=False)


def classify_rain(in_per_hr: float) -> Risk:
    return _classify(in_per_hr, RAIN_CUTS, inclusive_upper=True)


def classify_snow(in_per_hr: float) -> Risk:
    return _classify(in_per_hr, SNOW_CUTS, inclusive_upper=True)


def apply_load_rules(level: Risk, wind_mph: float, weight_lb: float) -> Risk:
    """Escalate `level` using the wind + load-weight rules."""
    if wind_mph >= 55:
        return Risk.NO_TRAVEL
    if wind_mph >= 45 and weight_lb > HEAVY_LOAD_WIND_45_LB:
        return Risk.NO_TRAVEL
    if wind_mph >= 35 and weight_lb > HEAVY_LOAD_WIND_35_LB:
        return max(level, Risk.SEVERE)
    return level


def assess(wind: float, rain: float, snow: float, weight_lb: float) -> Dict:
    """Return the final level for one checkpoint (worst component, then load rules)."""
    components = {
        "wind": classify_wind(wind),
        "rain": classify_rain(rain),
        "snow": classify_snow(snow),
    }
    base = max(components.values())
    final = apply_load_rules(base, wind, weight_lb)
    return {
        "level": final,
        "components": components,
        "escalated_by_load": final > base,
    }


def assess_weather(weather: WeatherCondition, weight_lb: float) -> Dict:
    """`assess` for a WeatherCondition."""
    return assess(weather.wind_mph, weather.rain_in_hr, weather.snow_in_hr, weight_lb)


def severity_score(level: Risk) -> int:
    """Numeric severity used for averages: Low 0, Moderate 1, High 2, Severe 3, No travel 4."""
    return int(level)


LEVEL_LABELS = ["Low", "Moderate", "High", "Severe", "No travel"]


def describe_rules() -> Dict:
    """The rules as data, generated from the constants above so docs can never drift from code."""
    wind = [f"under {WIND_CUTS[0]:g}",
            *[f"{WIND_CUTS[i]:g}–{WIND_CUTS[i + 1] - 1:g}" for i in range(3)],
            f"{WIND_CUTS[3]:g} or more"]

    def banded(cuts, nd):
        return [f"under {cuts[0]:.{nd}f}",
                *[f"{cuts[i]:.{nd}f}–{cuts[i + 1]:.{nd}f}" for i in range(3)],
                f"over {cuts[3]:.{nd}f}"]

    return {
        "levels": LEVEL_LABELS,
        "conditions": [
            {"key": "wind", "label": "Wind", "unit": "mph", "bands": wind},
            {"key": "rain", "label": "Rain", "unit": "in/hr", "bands": banded(RAIN_CUTS, 2)},
            {"key": "snow", "label": "Snow", "unit": "in/hr", "bands": banded(SNOW_CUTS, 1)},
        ],
        "load_rules": [
            "Wind of 55 mph or more: No travel for any load.",
            f"Wind 45–54 mph with a load over {HEAVY_LOAD_WIND_45_LB:,} lb: No travel.",
            f"Wind 35–44 mph with a load over {HEAVY_LOAD_WIND_35_LB:,} lb: Severe.",
        ],
        "combination": ("Wind, rain and snow are each rated on their own. A checkpoint takes the worst "
                        "of the three, then the load rules can raise it (never lower it)."),
        "edge_note": ("Wind bands include their lower edge (25 mph is Moderate). Rain and snow bands "
                      "include their upper edge, so 1.00 in/hr of rain is Severe and anything above is No travel."),
    }
