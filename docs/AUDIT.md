# Engineering audit

Scope: the whole repository (backend domain, services, API, settings; frontend components, state and map code; tests; Docker, CI and docs). Method: read the code, then write probes that try to make it produce unsafe or wrong answers, verify external-API facts against official documentation, fix what was proven wrong, and re-run everything. Every finding below has evidence and, where it is a defect, a regression test.

## What was and was not verified

| Verified by execution in this audit | Not verifiable from the audit environment |
|---|---|
| Backend and frontend test suites, type check, lint, production build | Live Mapbox and Open-Meteo responses (no outbound access to those hosts). Their behaviour was checked against official documentation and mocked with realistic payloads. |
| Backend booting under gunicorn with debug off and only runtime requirements | Map tile and layer rendering, and the heatmap slider on a real map (needs a Mapbox token and network). The map component was checked for graceful failure only. |
| The real built frontend driven in Chromium with the API mocked (form, autocomplete debounce, validation, loading, results, error, rules dialog, mobile layout, request counts) | Docker image builds and `docker compose up` (no Docker available). Files were reviewed and YAML validated. |
| | Deployment to Render and Vercel, and the Loom recording. None of this has been done. |

## Findings

Severity: **Critical** = unsafe or incorrect recommendations. **High** = violates the brief or a significant reliability or security problem. **Medium** = performance, usability, maintainability or deployment. **Low** = polish.

| ID | Sev | Finding | File | Evidence | Status |
|---|---|---|---|---|---|
| C1 | Critical | Rain and snow are Open-Meteo **preceding-hour sums** but were linearly interpolated like instant values, blending the hour of arrival with its neighbour. Heavy rain (1.20 in/hr, No Travel) was scored 0.10 (Moderate) at ETA 10:05 and 0.60 (Severe) at 10:30. | `apps/services/openmeteo.py` (`HourlySeries.value_at`) | Probe P1; docs list `rain`, `showers`, `snowfall` as "preceding hour sum" and `wind_speed_10m` as "instant". | Fixed. Wind interpolates; rain/snow use the hour containing the ETA. Tests: `test_rain_uses_the_hour_that_contains_the_eta`, `test_rain_hour_boundaries`, `test_wind_is_interpolated_but_rain_is_not`, `test_heavy_rain_in_the_arrival_hour_is_not_averaged_with_the_dry_hour_before`. |
| C2 | Critical | A checkpoint with **no forecast** was given level 0 and counted as Low miles, so a route with no weather data showed "clear", average risk 0, and beat a verified-calm route on speed. | `apps/services/analyzer.py`, `apps/domain/ranking.py` | Probe P3: route A with no data was recommended over route B. | Fixed. Unknown miles are tracked separately (`unknown_miles`), excluded from average risk, status becomes `unverified`, ranking tie-break and explanation note added. Tests: `test_route_with_no_forecast_does_not_beat_a_verified_calm_route`, `test_route_without_forecast_is_unverified_not_safe_and_does_not_win`, others in `test_ranking.py`. |
| H1 | High | Null values from the API became 0, which means "safe" (`v or 0.0`). | `apps/services/openmeteo.py` | Probe P2: snowfall null for every hour was reported as 0 in/hr. | Fixed. Nulls are unknown. Tests: `test_missing_values_are_unknown_never_zero`, `test_any_missing_variable_makes_that_hour_unknown`. |
| H2 | High | Units were assumed, not verified. Open-Meteo's `snowfall` is documented in "cm (inch)", so its unit depends on request parameters. | `apps/services/openmeteo.py` | Documentation review. | Fixed. Each response is read through `hourly_units` and converted to mph/inches; unknown units are an error. Tests: `test_metric_responses_are_converted_to_mph_and_inches`, `test_metres_per_second_and_knots`, `test_unknown_or_missing_units_are_errors_not_guesses`. |
| H3 | High | When **every route is Severe** the app recommended one with no warning. `delay_or_avoid` only covered "every route is No Travel". | `apps/domain/ranking.py` | Probe P7: two routes with 265 Severe miles each, `delay_or_avoid = False`. | Fixed. Tests: `test_all_routes_severe_advises_delay_and_names_the_least_risky`, `test_all_routes_severe_is_flagged_for_delay`. |
| H4 | High | Debug mode defaulted **on** when `DJANGO_DEBUG` was unset, with an insecure default secret key, and `testserver` in the allowed hosts. | `config/settings.py` | Probe P4. | Fixed. Debug is opt-in, a secret key is required otherwise, `testserver` removed. Tests in `test_settings.py`. |
| H5 | High | The claim "a departure up to 5 days ahead fits the 7-day forecast" is false late in the UTC day: the forecast starts at 00:00 UTC today, so only about 144 h are guaranteed ahead of now, but 5 days + 48 h heatmap needs 169 h. | `apps/services/openmeteo.py`, `apps/api/serializers.py` | Arithmetic; the original constant was 7 days. | Fixed. Forecast requested for 9 days; invariant asserted by `test_forecast_window_always_covers_departure_plus_heatmap`. |
| H6 | High | Provider alternatives that are practically the same road were presented as independent routes, and waypoint-fallback routes could be absurd detours. | `apps/services/mapbox.py` | Probes P5, P6: three lines about 1 km apart shown as 3 routes; a 3.75x longer route accepted. | Fixed. Duplicates dropped (more than 97% shared road); fallback routes limited to 1.5x the fastest and held to a 90% overlap standard. Tests in `test_mapbox.py`. |
| H7 | High | The browser build could embed a Mapbox **secret** token (Vite inlines `VITE_*` values into the public bundle). | `frontend/vite.config.ts`, `RouteMap.tsx` | Review; build with an `sk.` token succeeded. | Fixed. The build now fails for `sk.` tokens, and the map refuses to initialise with one. Verified in a real build and browser. |
| M1 | Medium | Directions could outlive the 60 s gunicorn timeout (one request plus up to four sequential fallbacks with 20 s timeouts) and had no retry for transient failures. | `apps/services/mapbox.py`, `apps/services/http.py` | Probe P9. | Fixed. 25 s budget for fallbacks, one retry on timeouts and 502/503/504, split connect/read timeouts. Tests: `test_fallback_stops_when_the_time_budget_is_spent`, `test_a_transient_failure_is_retried_once`. |
| M2 | Medium | A Mapbox 403 (token scope or URL restriction) and Open-Meteo 429 (rate limit) were reported as generic upstream errors. | `mapbox.py`, `openmeteo.py` | Probe P8. | Fixed with specific messages. |
| M3 | Medium | Heatmap hours were evaluated at the hour stamp, so rain lagged one hour behind wind and disagreed with checkpoint scoring. | `apps/services/heatmap.py` | Analysis after C1. | Fixed. Hour N describes the hour starting at N. Tests: `test_heatmap_hour_n_describes_the_hour_starting_at_n`. |
| M4 | Medium | Test dependencies (pytest) were in the production `requirements.txt` and installed into the Docker image. | `backend/requirements.txt` | Review. | Fixed. Runtime and dev requirements split. |
| M5 | Medium | After "Analyze", the route cards were below the fold on a 900 px screen, because the form fills the first screen and the warning box sat above the cards. | `frontend/src/App.tsx`, `RouteCards.tsx` | Screenshot in a real browser. | Fixed. Results scroll into view, cards come before warnings, a "Show map" shortcut on phones. Verified in the browser run. |
| M6 | Medium | The in-app "Choosing a route" list was static text, so it could drift from the ranking code (it already omitted the forecast-completeness criterion). | `RiskRulesDialog.tsx` | Screenshot review. | Fixed. Served from `/api/rules/`; a test ties its length to `rank_key`. |
| M7 | Medium | Geocode query length was unbounded. | `apps/api/views.py` | Review. | Fixed (2 to 200 characters). |
| M8 | Medium | CI would have failed after H4 (`manage.py check` needs a secret key) and had no lint step. | `.github/workflows/ci.yml` | Found while fixing H4. | Fixed. |
| L1 | Low | Route card header wrapped ("Route / C"), and the nav button wrapped on phones. | `styles.css`, `Navbar.tsx` | Screenshots. | Fixed. |
| L2 | Low | An unused import and several style findings. | various | `ruff check` (35 findings). | Fixed; `ruff check .` passes. |

## Verified correct (no change needed)

- **Thresholds and boundaries** match the brief, with the documented edge convention. `test_risk.py` covers 24.9/25, 34.9/35, 44.9/45, 54.9/55 mph, 0.099/0.10, 0.25/0.26, 0.50/0.51, 1.00/1.01 in/hr, and the equivalent snow edges.
- **Load rules** at 30,000/30,001 lb and 40,000/40,001 lb, and a load rule never lowers a level (`test_load_rule_never_downgrades`).
- **Mile accounting** sums to the route length (`test_risk_miles_sum_to_total_distance`, analyzer payload tests) and covers start and end without double counting.
- **Checkpoint sampling and ETAs**: marks include start and destination without duplicates, interpolation is monotonic, the truck factor scales durations, duplicate vertices don't crash.
- **Weather is evaluated at each checkpoint's ETA** (`test_weather_sampled_at_checkpoint_eta`), not at departure.
- **Rain and showers** are summed once each and snowfall is separate, per the documented definitions.
- **Ranking is deterministic** (`test_identical_routes_are_ordered_deterministically_by_id`) and a No Travel route never beats a safe one.
- **Domain layer is pure**: no Django, DRF or HTTP imports in `apps/domain/`.
- **CORS** returns an allow header only for configured origins; **no `.env` or token** is committed (secret-shape scan clean).

## Decisions worth knowing about

- **Unknown weather is a tie-break, not a penalty** (see README, assumption 7). With a forecast gap, a route with no known Severe or High miles can outrank a fully known "caution" route. It is clearly labelled, but a stricter policy is a legitimate alternative.
- **Mapbox vehicle dimensions are not set.** Mapbox documents `max_height`, `max_width` and `max_weight` with car-sized defaults. They were not added blind: the app does not collect truck dimensions, and an unverified change to a live API call could make every request fail. Listed under limitations.

## Commands executed and results

| Command | Result |
|---|---|
| `pytest -q` (backend) | 180 passed |
| `ruff check .` (backend) | All checks passed |
| `python manage.py check` (production-style: runtime requirements only, secret key set) | No issues |
| Same, with no secret key and debug unset | Refuses to start with a clear message |
| `gunicorn config.wsgi` (debug off): `GET /api/health/`, invalid `POST /api/analyze/`, `GET /nope` | 200; structured 400; bare 404 page with no debug details |
| `npx tsc --noEmit` (frontend) | No errors |
| `npm test` (frontend) | 23 passed |
| `npm run build` | Built; fails by design if `VITE_MAPBOX_TOKEN` is an `sk.` token |
| Chromium run of the built app with mocked API | Autocomplete: 1 geocode request for 6 keystrokes. Validation blocks weight 0. Three route cards with correct statuses. Selecting routes caused no extra analyze or heatmap requests (1 and 1). 422 error banner shows the server message. No horizontal overflow at 390 px. |
| Same, with a public-looking token | Map canvas initialises; unreachable style shows an error chip; no page errors |
| Same, with an `sk.` token | Map refuses to initialise and explains why |

Console errors seen in the browser run were Google Fonts being blocked in the sandbox and the intentional 422.
