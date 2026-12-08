# Requirements checklist

Status key: **Verified** = covered by an executed test or browser run in this repo. **Implemented, not verified live** = the code exists and is tested with mocks, but it needs a real Mapbox token, network access, or a deployment to confirm. **Not done** and **Deviation** are called out explicitly.

## Original assessment brief

| # | Requirement | Status | Evidence | Remaining |
|---|---|---|---|---|
| 1 | User enters origin and destination | Verified | Autocomplete tested in Chromium (debounced: 1 request for 6 keystrokes); API also accepts place names (`test_place_names_are_geocoded_by_the_backend`) | Live Mapbox geocoding not exercised from the audit environment |
| 2 | User enters departure date/time | Verified | Form + API validation tests (past, too far ahead, malformed) | None |
| 3 | User enters load weight | Verified | Validation in UI (browser) and API (`test_analyze_validation_errors`) | None |
| 4 | Generate 3 route options with a routing API | Implemented, not verified live | Mocked Mapbox tests: 3 routes, fallback, dedupe, detour limit. Per Mapbox docs a provider returns at most 2 alternatives and they do not always exist | Live behaviour on real trips. The app returns the genuinely available routes and warns when fewer than 3 exist |
| 5 | Sample weather every 10 / 25 / 50 miles | Verified | `test_interval_changes_checkpoint_count`, geometry tests | None |
| 6 | Use the truck's estimated arrival time at each checkpoint | Verified | `test_weather_sampled_at_checkpoint_eta`, ETA tests, the arrival-hour rain test | None |
| 7 | Calculate weather risk using the risk/load rules | Verified | `test_risk.py`: every band edge, all three load rules at their boundaries, combined conditions, units | None |
| 8 | Recommend the best route balancing risk and travel time | Verified | `test_ranking.py`: priority order, tie-breaks, No Travel, unknown forecast, all-unsafe advisory, determinism | Unknown-forecast policy is a documented choice (see README) |
| 9 | Show all routes, checkpoints, risk levels, ETAs, summaries on a map | Implemented, not verified live | Route cards, statuses, miles, ETAs verified in Chromium. Map layers (route lines, checkpoint circles, popups, legend) are type-checked and built, and the map component was checked for graceful failure | Needs a real Mapbox token and network to see the map layers render |
| 10 | Weather heatmap along the corridor with a 0-48 hour forecast slider | Implemented, not verified live | Backend: `build_heatmap` tests (hour semantics, unknown hours, 49 scores). Frontend: heatmap fetched once per analysis; selecting routes caused no extra requests | The slider and heatmap layer were not exercised on a rendered map. Slider code has no network calls by inspection |
| 11 | GitHub repository | Not done | n/a | You must push the repo (see submission checklist) |
| 12 | Hosted application | Not done | Render and Vercel configs exist and parse; production-style boot verified locally | You must deploy and smoke-test |
| 13 | 5-10 minute Loom walkthrough | Not done | Script in `docs/loom-script.md` | You must record it |

## Evaluation weights

| Area (weight) | Assessment |
|---|---|
| Routes, weather, risk and recommendation logic (40%) | Strongest area: audited, two critical correctness defects found and fixed, units verified against the API's own reported units, 180 backend tests. Weakest point: live Mapbox/Open-Meteo behaviour is unverified, and routing is not truck-aware |
| UI, map, heatmap smoothness and performance (40%) | Sidebar, form, cards, dialog, mobile layout and request behaviour verified in a browser. Map, heatmap rendering and slider smoothness unverified until run with a token. Performance measures in place: batched weather, geometry simplification, gzip, memoization, rAF-throttled slider |
| Code quality (15%) | Pure domain layer, typed, linted, tested, runtime/dev requirements split, CI with lint, type check, tests and build |
| Documentation and walkthrough (5%) | README, API reference, assumptions, audit, checklists. Walkthrough not recorded yet |

## Additional requirements from the build specification

| Requirement | Status | Note |
|---|---|---|
| Pure-Python domain layer with `WeatherCondition`, `RouteOption`, `Checkpoint`, `RouteAnalysis` | Verified | `apps/domain/models.py`; no framework imports |
| `risk.py`: classification, load rules, overall risk, severity scoring | Verified | |
| `geometry.py`: haversine, route distance, sampling, ETA, interpolation | Verified | |
| `ranking.py`: scoring, comparison, selection | Verified | |
| Mapbox geocoding and directions with timeouts and errors | Implemented, not verified live | Mocked: 401, 403, 422/NoRoute, 429, timeouts, malformed JSON |
| Open-Meteo: batching, units, caching, failure handling | Implemented, not verified live | Mocked with realistic responses; unit conversion tested |
| Forecast outside the window is flagged, never invented | Verified | |
| `POST /api/analyze/` with the specified request shape | Verified | `origin`/`destination` as text or coordinates, `departure_time`, `load_weight`, `checkpoint_interval` |
| Validation and structured errors | Verified | 400, 422, 502, 503, JSON 500 |
| Professional navigation bar, trip form, route cards, map, legend | Verified in Chromium except the map | |
| Distinct route colours, selected-route highlight, checkpoint popups | Implemented, not verified live | Colour distinctness is unit-tested |
| React, TypeScript (strict), Vite | Verified | |
| **Tailwind CSS** | **Deviation** | Plain CSS with design tokens was used. Reason and trade-off in the README |
| Mapbox GL JS | Verified (builds) | |
| Docker, Docker Compose | Implemented, not verified | No Docker in the audit environment; compose has health checks |
| Env-based config, no secrets in source | Verified | Secret scan clean; separate server and browser tokens; build refuses `sk.` in the browser |
| Tests do not need real credentials | Verified | All external calls mocked |
