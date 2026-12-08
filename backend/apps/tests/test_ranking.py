from datetime import datetime, timezone
import pytest
from apps.domain.models import Checkpoint
from apps.domain.ranking import risk_miles, summarize, recommend
import random
from apps.domain.ranking import compare_routes, safety_status

T = datetime(2026, 12, 7, tzinfo=timezone.utc)


def cps(levels, interval=25, total=None):
    marks = [i * interval for i in range(len(levels))]
    if total is not None:
        marks[-1] = total
    return [Checkpoint(m, 0, 0, T, level=l) for m, l in zip(marks, levels)]


def route(rid, levels, duration_s=3600, total=None):
    c = cps(levels, total=total)
    return summarize(rid, c[-1].mile, duration_s, c)


def test_risk_miles_sum_to_total_distance():
    c = cps([0, 1, 3, 2, 0], total=90)
    assert sum(risk_miles(c).values()) == pytest.approx(90)


def test_risk_miles_ownership():
    # 0,25,50 -> owners: [0,12.5],[12.5,37.5],[37.5,50]
    m = risk_miles(cps([0, 3, 0]))
    assert m[3] == pytest.approx(25)
    assert m[0] == pytest.approx(25)


def test_fewest_severe_wins_over_speed():
    a = route("A", [0, 3, 3, 0], duration_s=3000)
    b = route("B", [0, 1, 1, 0], duration_s=9000)
    rec = recommend([a, b])
    assert rec.route_id == "B"
    assert "Severe" in rec.explanation and "longer" in rec.explanation


def test_high_breaks_severe_tie():
    a = route("A", [0, 2, 2, 0], duration_s=3000)
    b = route("B", [0, 1, 1, 0], duration_s=5000)
    assert recommend([a, b]).route_id == "B"


def test_avg_risk_breaks_tie_then_duration():
    a = route("A", [1, 1, 1, 1], duration_s=3000)
    b = route("B", [0, 0, 1, 1], duration_s=5000)   # lower avg risk
    assert recommend([a, b]).route_id == "B"
    c = route("C", [1, 1, 1, 1], duration_s=2000)   # same risk as A, faster
    assert recommend([a, c]).route_id == "C"


def test_no_travel_route_ranked_last():
    a = route("A", [0, 4, 0], duration_s=1000)
    b = route("B", [0, 3, 0], duration_s=9000)
    assert recommend([a, b]).route_id == "B"


def test_all_routes_no_travel_flags_delay():
    a = route("A", [0, 4, 0])
    b = route("B", [4, 4, 4])
    rec = recommend([a, b])
    assert rec.delay_or_avoid is True


def test_single_route_and_empty():
    assert recommend([route("A", [0, 0])]).route_id == "A"
    assert recommend([]).route_id is None


def test_fastest_and_safest_explanation():
    a = route("A", [0, 0, 0], duration_s=1000)
    b = route("B", [0, 2, 0], duration_s=2000)
    rec = recommend([a, b])
    assert rec.route_id == "A"
    assert "faster" in rec.explanation or "High" in rec.explanation


# ---- spec additions: determinism, comparison, safety status ----


def test_identical_routes_are_ordered_deterministically_by_id():
    routes = [route("C", [0, 1, 0]), route("A", [0, 1, 0]), route("B", [0, 1, 0])]
    for seed in range(5):
        random.Random(seed).shuffle(routes)
        assert recommend(routes).ranked_ids == ["A", "B", "C"]


def test_compare_routes_orders_by_the_ranking_priorities():
    safe, severe = route("A", [0, 0, 0]), route("B", [0, 3, 0])
    assert compare_routes(safe, severe) == -1
    assert compare_routes(severe, safe) == 1
    assert compare_routes(safe, safe) == 0


def test_travel_time_is_last_priority_not_first():
    slow_safe = route("A", [0, 0, 0], duration_s=20_000)
    fast_risky = route("B", [0, 2, 0], duration_s=1_000)
    assert recommend([fast_risky, slow_safe]).route_id == "A"


def test_no_travel_route_is_never_recommended_over_a_safe_alternative():
    closed_but_fast = route("A", [4, 4, 4], duration_s=100)
    safe_but_slow = route("B", [0, 0, 0], duration_s=99_999)
    rec = recommend([closed_but_fast, safe_but_slow])
    assert rec.route_id == "B" and rec.delay_or_avoid is False


def test_safety_status_names_the_worst_condition():
    mk = lambda **m: {0: 0.0, 1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0, **{int(k[1:]): v for k, v in m.items()}}  # noqa: E731
    assert safety_status(mk(L0=100)) == "clear"
    assert safety_status(mk(L0=90, L1=10)) == "acceptable"
    assert safety_status(mk(L0=90, L2=10)) == "caution"
    assert safety_status(mk(L0=90, L2=5, L3=5)) == "dangerous"
    assert safety_status(mk(L0=90, L4=10)) == "no_travel"
    assert safety_status(mk(L0=99.8, L3=0.2)) == "clear"       # sub-mile slivers don't count


# ---- missing forecast is never "safe" ------------------------------------------------
def route_u(rid, levels, unknown=(), duration_s=3600):
    """Like route(), but checkpoints at the indices in `unknown` have no forecast."""
    marks = [i * 25 for i in range(len(levels))]
    c = [Checkpoint(m, 0, 0, T, level=(-1 if i in unknown else l), forecast_available=i not in unknown)
         for i, (m, l) in enumerate(zip(marks, levels))]
    return summarize(rid, c[-1].mile, duration_s, c)


def test_unknown_forecast_miles_are_tracked_separately_and_not_counted_as_low():
    r = route_u("A", [0, 0, 0, 0, 0], unknown=(1, 2, 3))
    assert r.miles_by_level[0] == pytest.approx(25.0)          # only the two known end checkpoints' share
    assert r.miles_by_level[-1] == pytest.approx(75.0)
    assert sum(r.miles_by_level.values()) == pytest.approx(100.0)


def test_average_risk_ignores_unknown_miles():
    r = route_u("A", [4, 0, 0, 0, 0], unknown=(1, 2, 3, 4))      # only the first 12.5 mi are known
    assert r.avg_risk == pytest.approx(4.0)                      # not diluted by unknown miles


def test_safety_status_is_unverified_when_the_forecast_is_incomplete():
    assert safety_status({0: 50.0, 1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0, -1: 50.0}) == "unverified"
    assert safety_status({0: 0.0, 1: 40.0, 2: 0.0, 3: 0.0, 4: 0.0, -1: 60.0}) == "unverified"
    assert safety_status({0: 90.0, 1: 0.0, 2: 10.0, 3: 0.0, 4: 0.0, -1: 5.0}) == "caution"   # known danger wins
    assert safety_status({0: 100.0, 1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0, -1: 0.4}) == "clear"    # sub-mile sliver


def test_route_with_no_forecast_does_not_beat_a_verified_calm_route():
    """Regression (audit P3): an unscored route used to look like 100% Low risk and win on speed."""
    unscored_fast = route_u("A", [0, 0, 0, 0], unknown=(0, 1, 2, 3), duration_s=1_000)
    verified_slow = route_u("B", [0, 0, 0, 0], duration_s=9_000)
    assert recommend([unscored_fast, verified_slow]).route_id == "B"


def test_known_severe_miles_still_outrank_unknown_miles():
    """Documented policy: ranking uses the data we have. Unknown is a tie-break, plus a visible warning."""
    unscored = route_u("A", [0, 0, 0, 0], unknown=(1, 2))
    severe_known = route("B", [0, 3, 3, 0])
    rec = recommend([unscored, severe_known])
    assert rec.route_id == "A" and "no forecast" in rec.explanation


def test_explanation_warns_when_the_recommended_route_has_unknown_miles():
    a = route_u("A", [0, 0, 0, 0], unknown=(3,))
    b = route("B", [0, 2, 2, 0])
    assert "have no forecast yet" in recommend([a, b]).explanation


# ---- delay / avoid when every alternative is unsafe ----------------------------------
def test_all_routes_severe_advises_delay_and_names_the_least_risky():
    """Regression (audit P7): three 'dangerous' routes used to be recommended with no warning."""
    a, b = route("A", [0, 3, 3, 0]), route("B", [0, 3, 0, 0])
    rec = recommend([a, b])
    assert rec.delay_or_avoid is True and rec.route_id == "B"
    assert "Severe" in rec.explanation and "delay" in rec.explanation.lower()


def test_one_safe_alternative_means_no_delay_advisory():
    rec = recommend([route("A", [0, 3, 3, 0]), route("B", [0, 2, 1, 0])])
    assert rec.delay_or_avoid is False and rec.route_id == "B"


def test_high_risk_alone_does_not_trigger_the_delay_advisory():
    assert recommend([route("A", [0, 2, 2, 0]), route("B", [0, 2, 0, 0])]).delay_or_avoid is False


def test_no_travel_message_differs_from_severe_message():
    assert "No Travel" in recommend([route("A", [4, 4]), route("B", [0, 4])]).explanation


def test_ranking_criteria_documentation_matches_the_sort_key():
    """rank_key has one element per criterion plus the route-id tie-break; keep the docs in step."""
    from apps.domain.ranking import RANKING_CRITERIA, rank_key
    assert len(RANKING_CRITERIA) == len(rank_key(route("A", [0, 0]))) - 1
