"""Mile accounting, route summaries and recommendation. Pure Python.

Ranking order (spec) with two documented additions:
  0. fewest No Travel miles          (a closed road never beats a safe alternative)
  1. fewest Severe miles
  2. fewest High miles
  3. lowest average risk             (over miles that HAVE a forecast)
  4. fewest miles with no forecast   (extension: on a tie, prefer the route we can vouch for)
  5. shortest travel time
  6. route id                        (deterministic last resort)
Miles are rounded to whole miles before comparing so that a fraction of a mile cannot outweigh a
route that is much faster. Miles without a forecast are tracked separately under UNKNOWN_LEVEL and
are never counted as Low.
"""
from __future__ import annotations

from typing import Dict, List, Sequence

from .models import Checkpoint, Recommendation, RouteAnalysis
from .risk import UNKNOWN_LEVEL, Risk, severity_score

AVG_RISK_PRECISION = 2

# Human-readable ranking order, served by /api/rules/ so the UI can never drift from rank_key().
RANKING_CRITERIA = [
    "Fewest No Travel miles, so a closed road never beats a safe alternative.",
    "Fewest Severe miles.",
    "Fewest High-risk miles.",
    "Lowest average risk, over the miles that have a forecast.",
    "Fewest miles with no forecast, so on a tie the route we can vouch for wins.",
    "Shortest travel time.",
]


def risk_miles(checkpoints: Sequence[Checkpoint]) -> Dict[int, float]:
    """Each checkpoint owns the miles halfway to its neighbours (clipped to the route).

    Keys 0..4 are the risk levels; UNKNOWN_LEVEL (-1) holds miles with no forecast.
    """
    miles: Dict[int, float] = {int(r): 0.0 for r in Risk}
    miles[UNKNOWN_LEVEL] = 0.0
    n = len(checkpoints)
    for i, c in enumerate(checkpoints):
        lo = c.mile if i == 0 else (checkpoints[i - 1].mile + c.mile) / 2
        hi = c.mile if i == n - 1 else (c.mile + checkpoints[i + 1].mile) / 2
        level = int(c.level) if c.forecast_available else UNKNOWN_LEVEL
        miles[level] += hi - lo
    return miles


def average_risk(miles: Dict[int, float]) -> float:
    """Distance-weighted average severity over miles that have a forecast."""
    known = {lvl: m for lvl, m in miles.items() if lvl != UNKNOWN_LEVEL}
    total = sum(known.values())
    if total <= 0:
        return 0.0
    return sum(severity_score(Risk(lvl)) * m for lvl, m in known.items()) / total


def summarize(route_id: str, distance_mi: float, duration_s: float,
              checkpoints: List[Checkpoint]) -> RouteAnalysis:
    miles = risk_miles(checkpoints)
    return RouteAnalysis(id=route_id, distance_mi=distance_mi, duration_s=duration_s,
                         checkpoints=checkpoints, miles_by_level=miles,
                         avg_risk=average_risk(miles))


def rank_key(r: RouteAnalysis):
    m = r.miles_by_level
    return (round(m[int(Risk.NO_TRAVEL)]),
            round(m[int(Risk.SEVERE)]),
            round(m[int(Risk.HIGH)]),
            round(r.avg_risk, AVG_RISK_PRECISION),
            round(m.get(UNKNOWN_LEVEL, 0.0)),
            r.duration_s,
            r.id)


def compare_routes(a: RouteAnalysis, b: RouteAnalysis) -> int:
    """-1 if `a` is preferred, 1 if `b` is preferred, 0 only if they are indistinguishable."""
    ka, kb = rank_key(a), rank_key(b)
    return (ka > kb) - (ka < kb)


def _miles(miles: Dict[int, float], level: int) -> int:
    return round(miles.get(level, 0.0))


def safety_status(miles_by_level: Dict[int, float]) -> str:
    """One word for the worst conditions a route contains (whole miles, like the ranking).

    A route whose forecast is incomplete is never called "clear" or "acceptable": it is "unverified".
    """
    if _miles(miles_by_level, int(Risk.NO_TRAVEL)) > 0:
        return "no_travel"
    if _miles(miles_by_level, int(Risk.SEVERE)) > 0:
        return "dangerous"
    if _miles(miles_by_level, int(Risk.HIGH)) > 0:
        return "caution"
    if _miles(miles_by_level, UNKNOWN_LEVEL) > 0:
        return "unverified"
    if _miles(miles_by_level, int(Risk.MODERATE)) > 0:
        return "acceptable"
    return "clear"


def _is_unsafe(r: RouteAnalysis) -> bool:
    return (_miles(r.miles_by_level, int(Risk.SEVERE)) > 0
            or _miles(r.miles_by_level, int(Risk.NO_TRAVEL)) > 0)


def _mins(seconds: float) -> int:
    return int(round(abs(seconds) / 60))


def explain(best: RouteAnalysis, routes: Sequence[RouteAnalysis]) -> str:
    others = [r for r in routes if r.id != best.id]
    if not others:
        text = f"{best.id} is the only route available."
    else:
        fastest = min(routes, key=lambda r: r.duration_s)
        S, H, N = int(Risk.SEVERE), int(Risk.HIGH), int(Risk.NO_TRAVEL)

        # Compare against the route that would otherwise be the natural choice (fastest).
        ref = fastest if fastest.id != best.id else min(others, key=rank_key)
        parts = []
        for label, lvl in (("No Travel", N), ("Severe", S), ("High", H)):
            b, o = best.miles_by_level[lvl], ref.miles_by_level[lvl]
            if round(b) != round(o):
                parts.append(f"{round(b)} {label} miles vs {round(o)} on {ref.id}")
                break
        if not parts:
            if round(best.avg_risk, 2) != round(ref.avg_risk, 2):
                parts.append(f"lower average risk ({best.avg_risk:.2f} vs {ref.avg_risk:.2f} on {ref.id})")
            else:
                parts.append(f"equal weather risk to {ref.id}")

        delta = best.duration_s - ref.duration_s
        if _mins(delta) == 0:
            timing = "same travel time"
        elif delta > 0:
            timing = f"{_mins(delta)} min longer"
        else:
            timing = f"{_mins(delta)} min faster"
        text = f"{best.id} recommended: {parts[0]}; {timing}."

    unknown = _miles(best.miles_by_level, UNKNOWN_LEVEL)
    if unknown > 0:
        text += f" Note: {unknown} miles of this route have no forecast yet."
    return text


def recommend(routes: Sequence[RouteAnalysis]) -> Recommendation:
    if not routes:
        return Recommendation(None, [], "No routes available.", False)
    ranked = sorted(routes, key=rank_key)
    ids = [r.id for r in ranked]
    best = ranked[0]
    if all(_miles(r.miles_by_level, int(Risk.NO_TRAVEL)) > 0 for r in routes):
        return Recommendation(
            best.id, ids,
            "Every route has No Travel conditions. Delay your departure or avoid this trip.",
            delay_or_avoid=True)
    if all(_is_unsafe(r) for r in routes):
        sev = _miles(best.miles_by_level, int(Risk.SEVERE))
        return Recommendation(
            best.id, ids,
            f"Every route has Severe conditions. Consider delaying your departure. "
            f"The least risky option is {best.id}, with {sev} Severe miles.",
            delay_or_avoid=True)
    return Recommendation(best.id, ids, explain(best, routes))
