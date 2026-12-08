# Loom walkthrough script (target 8 minutes, limit 5–10)

**Before recording**
- Open the hosted API's `/api/health/` once so the free instance is awake.
- Have the repo open in an editor with `risk.py`, `geometry.py`, `ranking.py` and the tests ready.
- Pick a long trip (for example Denver to Chicago) and one short trip. Run each once so the weather cache is warm.
- Live weather is not repeatable. If no route shows a load-weight difference on recording day, show the deterministic test instead: `test_load_weight_flips_recommendation` in `backend/apps/tests/test_analyzer.py`.

## 0:00–0:45 The problem and a live run
- One sentence: a driver needs the route with the least dangerous weather *when they will be there*, for their load.
- Enter start, end, tomorrow morning, 42,000 lb. Press **Find safest route**.

## 0:45–2:30 The UI
- The nav bar's **How risk is scored** dialog: it reads `/api/rules/`, generated from the same constants as the code.
- The three routes, each in its own colour, with the Recommended badge, safety status, severe and high-risk miles, and the one-line explanation.
- The risk bar on each card: miles at each level. Click a card and the map recolors that route by risk.
- Click a checkpoint: ETA, wind/rain/snow values, and a note if the load weight raised the level.
- Change the weight and the check interval, re-run, and show how results change.

## 2:30–4:00 The heatmap
- Drag the slider. Point out that the weather changes while no network request fires (open the network tab).
- The ribbon under the slider shows the worst risk for each hour. Press play.

## 4:00–6:30 Code tour (spend the most time here)
- `domain/risk.py`: the thresholds, edge conventions and the three load rules. Show `test_risk.py` boundary tests.
- `services/openmeteo.py`: the part most people get wrong. Wind is an instant value, rain and snow are preceding-hour sums, units are read from the response and converted, and null means unknown (never zero). Show the heavy-rain-at-10:05 test.
- `domain/geometry.py`: cumulative distance and time, checkpoint interpolation, ETA with the truck factor.
- `domain/ranking.py`: the mile-ownership rule, the ranking key, unknown-forecast handling, and the delay advisory when every route is unsafe. Show a tie-break test.
- `services/analyzer.py`: the pipeline in one function.

## 6:30–7:30 Architecture and assumptions
- The diagram from the README. Domain layer has no Django or HTTP, so logic is testable on its own.
- One batched weather call per analysis, 0.1° cell cache, mocked external APIs in tests.
- Mention the audit: two critical correctness defects were found and fixed (precipitation timing, unknown weather counted as safe). See `docs/AUDIT.md`.
- Assumptions to mention: interval is user-selectable, worst-of-three, band edges, 1.15 truck factor, No travel ranks last, forecast horizon.

## 7:30–8:00 Trade-offs and next steps
- Car-profile routing, no gusts, no rest breaks.
- Next: a truck-aware routing provider and departure-time optimization.
