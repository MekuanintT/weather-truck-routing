"""Plain dataclasses shared by the domain layer. No Django, HTTP or API-client imports."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Tuple

LatLon = Tuple[float, float]


@dataclass(frozen=True)
class WeatherCondition:
    """Weather at one place and time, always in the units the risk rules use."""
    wind_mph: float
    rain_in_hr: float
    snow_in_hr: float


@dataclass
class RouteOption:
    """One drivable route as returned by a routing provider (before weather analysis)."""
    coords: List[LatLon]               # (lat, lon) vertices
    seg_durations_s: List[float]       # len(coords) - 1, car-profile seconds per segment
    distance_mi: float
    duration_s: float                  # car-profile duration; the truck factor is applied later
    summary: str = ""                  # e.g. "I-80 E, I-76 E"


@dataclass
class Checkpoint:
    mile: float
    lat: float
    lon: float
    eta: datetime
    weather: Optional[WeatherCondition] = None
    level: int = 0                     # Risk value (0..4), or -1 (UNKNOWN_LEVEL) when there is no forecast
    components: Dict[str, int] = field(default_factory=dict)
    escalated_by_load: bool = False
    forecast_available: bool = True


@dataclass
class RouteAnalysis:
    id: str
    distance_mi: float
    duration_s: float
    checkpoints: List[Checkpoint]
    miles_by_level: Dict[int, float]
    avg_risk: float


@dataclass
class Recommendation:
    route_id: Optional[str]
    ranked_ids: List[str]
    explanation: str
    delay_or_avoid: bool = False
