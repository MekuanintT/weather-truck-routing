# Weather-aware truck routing

A React + Django app that helps a truck driver pick the safest route. For a trip it finds up to three routes, checks the weather at every checkpoint **at the time the truck will actually be there**, applies the wind/rain/snow risk rules and the load-weight rules, and recommends the best route. A heatmap with a 0-48 hour slider shows how the weather along the corridor changes.

> Add a screenshot here: `docs/screenshot.png`
> Live app: `<your Vercel URL>` | API health check: `<your Render URL>/api/health/` | Walkthrough: `<your Loom URL>`
>
> Status: not deployed yet. See [docs/SUBMISSION_CHECKLIST.md](docs/SUBMISSION_CHECKLIST.md). The engineering audit is in [docs/AUDIT.md](docs/AUDIT.md) and the requirement-by-requirement status in [docs/REQUIREMENTS_CHECKLIST.md](docs/REQUIREMENTS_CHECKLIST.md).

## How it works

```mermaid
flowchart LR
  UI[React + Mapbox GL] -- POST /api/analyze --> API[Django REST API]
  UI -- POST /api/heatmap --> API
  UI -- GET /api/geocode, /api/rules --> API
  API --> MB[Mapbox Directions + Geocoding]
  API --> OM[Open-Meteo hourly forecast]
  API --- C[(Cache: weather per 0.1 degree cell, 30 min)]
  subgraph Domain [domain/: pure Python, no Django or HTTP]
    R[risk.py] --- G[geometry.py] --- K[ranking.py] --- M[models.py]
  end
  API --> Domain
```

1. **Routes.** Mapbox Directions returns up to 3 routes (its documentation: up to two alternatives, and "such a route does not exist in all circumstances"). Near-identical alternatives (more than 97% shared road) are dropped. If fewer than 3 remain, the backend asks again through waypoints beside the midpoint, and keeps a result only if it is distinct (90% overlap or less) and not an absurd detour (at most 1.5x the fastest route in distance and time). The app never invents a route: if only one or two distinct routes exist, it shows those and says so.
2. **Checkpoints and ETAs.** Each route is sampled every 10, 25 or 50 miles (your choice, default 25), plus the start and the destination. The ETA at a checkpoint is the departure time plus the cumulative drive time to that point (interpolated within the segment), times a truck factor.
3. **Weather at arrival time.** One batched, cached Open-Meteo request covers every checkpoint on every route. See [Weather data](#weather-data) for exactly how values are read.
4. **Risk.** Each checkpoint is classified from the worst of wind, rain and snow, then the load rules can raise it (never lower it).
5. **Miles, ranking and explanation.** See [Recommendation logic](#recommendation-logic).
6. **Heatmap.** The analysis returns up to 300 corridor points. The UI fetches their risk for hours 0-48 **once**; the slider then only swaps a weight property locally, with no network calls.

## Weather data

These points were checked against the Open-Meteo documentation:

- `wind_speed_10m` is an **instant** value, so it is interpolated linearly between hourly stamps.
- `rain`, `showers` and `snowfall` are **preceding-hour sums**: the value stamped 11:00 describes 10:00-11:00. They are never interpolated; a checkpoint uses the hour that contains its ETA.
- `rain + showers` is the liquid rate and `snowfall` is separate (precipitation = rain + showers + snowfall water equivalent), so nothing is double-counted or omitted.
- **Units are never assumed.** The request asks for mph and inches, but every response is read through its own `hourly_units` and converted to mph and inches (km/h, m/s, knots, mm and cm are all handled). An unrecognised unit, or a response without units, is an error instead of a guess.
- **Missing values are unknown, never zero.** A null in any of the four variables makes that hour unknown, and so does an ETA beyond the forecast window. Unknown checkpoints are drawn grey, listed in `warnings`, reported as `unknown_miles`, left out of the average risk, and the route's status becomes `unverified` instead of "clear".
- The forecast is requested for 9 days from 00:00 UTC today. A departure may be up to 5 days ahead, so even late in the UTC day the 48-hour heatmap fits (this is asserted by a test).
- Wind is sustained 10 m wind, not gusts.

## Run it locally

You need a Mapbox account. For local testing one **public** token (`pk.`) can be used in both places. For anything deployed, use a separate secret token (`sk.`) for the backend and a URL-restricted public token for the browser.

### With Docker
```bash
cp .env.example .env        # fill in MAPBOX_TOKEN and VITE_MAPBOX_TOKEN
docker compose up --build   # UI on :5173, API on :8000, Redis for the cache
```

### Without Docker
```bash
cp .env.example .env        # repo root; set MAPBOX_TOKEN (keep DJANGO_DEBUG=1 for local use)

# backend (Python 3.12+)
cd backend
python -m venv .venv
source .venv/Scripts/activate    # Git Bash on Windows;  macOS/Linux: source .venv/bin/activate
                                 # PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python manage.py runserver       # http://localhost:8000

# frontend (Node 20+), in a second terminal
cd frontend
cp .env.example .env             # set VITE_MAPBOX_TOKEN (a public pk. token)
npm install
npm run dev                      # http://localhost:5173
```
If the backend stops with "DJANGO_SECRET_KEY is not set", your `.env` is missing or does not contain `DJANGO_DEBUG=1` and `DJANGO_SECRET_KEY`. That is deliberate: debug mode is off unless you switch it on.

### Tests and checks
```bash
cd backend  && ruff check . && pytest -q   # risk rules, geometry, ranking, services, API; external APIs mocked
cd frontend && npx tsc --noEmit && npm test && npm run build
```

## Configuration

| Variable | Where | Purpose |
|---|---|---|
| `MAPBOX_TOKEN` | backend | Directions and geocoding. Server-side only; never sent to the browser. |
| `DJANGO_SECRET_KEY` | backend | Required unless `DJANGO_DEBUG=1`. |
| `DJANGO_DEBUG` | backend | Off unless set to `1`. Never enable in production. |
| `ALLOWED_HOSTS` | backend | Comma-separated hostnames. Render's hostname is added automatically. |
| `CORS_ORIGINS` | backend | Comma-separated frontend origins. |
| `REDIS_URL` | backend | Optional shared weather cache. Only set it when Redis is running; if Redis is down the API keeps working, with caching and rate limiting skipped (a warning is logged). |
| `TRUCK_DURATION_FACTOR` | backend | Default `1.15`. |
| `WEATHER_CACHE_TTL_S` | backend | Default `1800`. |
| `OPEN_METEO_API_KEY` | backend | Optional paid Open-Meteo key. The free tier is limited per IP address and Render's free instances share IPs, so rate-limit errors can happen; the backend retries twice, and a key removes the problem. |
| `API_THROTTLE` / `NUM_PROXIES` | backend | Rate limit (default `60/min`). Set `NUM_PROXIES=1` behind a proxy. |
| `LOG_LEVEL` | backend | Default `INFO`. |
| `VITE_API_URL` | frontend | API base URL, for example `http://localhost:8000/api`. |
| `VITE_MAPBOX_TOKEN` | frontend | **Public** token for the map, baked into the bundle. The build fails if it is a secret (`sk.`) token. |

## API

Errors always look like `{"error": "<message>", "details": {...}}`. Status codes: `400` invalid input (including start and end too close together), `422` no drivable route or a place name that can't be found, `502` an upstream API failed, `503` the server is missing, or Mapbox rejected, its token. Unexpected errors return JSON too (`500`); in development mode the message names the cause.

### `POST /api/analyze/`
```json
{ "origin": "Addis Ababa, Ethiopia",
  "destination": "Bahir Dar, Ethiopia",
  "departure_time": "2026-12-08T08:00:00Z",
  "load_weight": 35000,
  "checkpoint_interval": 25 }
```
- `origin` and `destination` are either a **place name**, which the backend geocodes (first match), or exact coordinates: `{"lat": 9.03, "lon": 38.74}`. The web app sends the coordinates of the suggestion you picked.
- `load_weight` is in pounds (1 to 150,000). `checkpoint_interval` is 10, 25 or 50 miles (default 25).
- `departure_time` must not be in the past and must be within 5 days. A time without a UTC offset is read as UTC.

Response (abridged):
```json
{ "origin": {"label": "Addis Ababa, Ethiopia", "lat": 9.03, "lon": 38.74},
  "destination": {"label": "Bahir Dar, Amhara, Ethiopia", "lat": 11.59, "lon": 37.39},
  "recommended_route_id": "B",
  "ranked_route_ids": ["B", "A", "C"],
  "explanation": "B recommended: 0 Severe miles vs 14 on A; 22 min longer.",
  "delay_or_avoid": false,
  "warnings": [],
  "routes": [{
    "id": "B", "label": "I-80 E",
    "summary": { "distance_mi": 1004.2, "duration_s": 51840, "eta": "...",
                 "miles_by_level": {"low": 800.0, "moderate": 150.0, "high": 54.2, "severe": 0, "no_travel": 0},
                 "unknown_miles": 0, "severe_miles": 0, "high_miles": 54.2, "avg_risk": 0.27,
                 "safety_status": "caution", "has_no_travel": false, "forecast_complete": true },
    "geometry": { "type": "LineString", "coordinates": [[-104.99, 39.74], "..."] },
    "checkpoints": [{ "mile": 25.0, "lat": 39.9, "lon": -104.5, "eta": "...",
                      "wind_mph": 18.2, "rain_in_hr": 0.0, "snow_in_hr": 0.0,
                      "level": 0, "level_name": "low",
                      "components": {"wind": "low", "rain": "low", "snow": "low"},
                      "escalated_by_load": false, "forecast_available": true }] }],
  "heatmap_points": [{"lat": 39.74, "lon": -104.99}] }
```
- `safety_status`: `clear`, `acceptable`, `caution` (has High miles), `dangerous` (has Severe miles), `no_travel`, or `unverified` (part of the route has no forecast and nothing worse is known).
- A checkpoint with no forecast has `level: -1`, `level_name: "unknown"`, `forecast_available: false` and null weather values.
- `delay_or_avoid` is true when **every** route has Severe or No Travel miles. `explanation` then says which, and names the least risky route.
- Route `geometry` is simplified for transport (about 33 m tolerance, at most 5,000 vertices). Checkpoints and risk use the full-resolution route.

### `POST /api/heatmap/`
Body: `{"points": [{"lat":..,"lon":..}], "departure_time": "...", "load_weight": 35000}` (at most 400 points, normally the `heatmap_points` from `/analyze/`).
Returns `{"base_time", "hours": [0..48], "times": [49 ISO times], "points": [{"lat","lon","scores": [49 levels 0-4, or null for no forecast]}]}`. Hour 0 is the departure hour, and hour N describes the hour starting at that time (the same hour a checkpoint with an ETA inside it is scored against).

### `GET /api/geocode/?q=denver`
Returns `{"results": [{"label": "Denver, Colorado, United States", "lat": 39.74, "lon": -104.99}]}`. `q` must be 2-200 characters.

### `GET /api/rules/`
The risk bands, load rules, combination rule and ranking order as data. The "How risk is scored" dialog reads this endpoint, so the in-app documentation is generated from the same constants the logic uses.

### `GET /api/health/`
Returns `{"status": "ok"}`.

## Risk rules

| Condition | Low | Moderate | High | Severe | No travel |
|---|---|---|---|---|---|
| Wind (mph) | < 25 | 25-34 | 35-44 | 45-54 | >= 55 |
| Rain (in/hr) | < 0.10 | 0.10-0.25 | 0.25-0.50 | 0.50-1.00 | > 1.00 |
| Snow (in/hr) | < 0.5 | 0.5-1.0 | 1.0-2.0 | 2.0-3.0 | > 3.0 |

Wind bands include their lower edge (25 mph is Moderate). Rain and snow bands include their upper edge, matching the brief's "> 1.00" and "> 3.0": 0.25 in/hr of rain is Moderate, 1.00 is Severe, 1.01 is No travel.

Load rules (applied after the table; they only ever raise a level):
- Wind >= 55 mph: No travel for any load.
- Wind 45-54 mph and load over 30,000 lb: No travel.
- Wind 35-44 mph and load over 40,000 lb: at least Severe.

Wind, rain and snow are rated separately; a checkpoint takes the **worst** of the three. Code: `backend/apps/domain/risk.py`. Tests cover every band edge and every load-rule boundary.

## Recommendation logic

Each checkpoint "owns" the miles halfway to its neighbours, which gives **miles at each risk level** for a route (they always add up to the route's length; miles with no forecast are tracked separately). Routes are ordered by:

0. fewest **No travel** miles (a closed road never beats a safe alternative)
1. fewest **Severe** miles
2. fewest **High** miles
3. lowest **average risk** (distance-weighted, 0-4, over miles that have a forecast)
4. fewest miles **with no forecast** (extension: on a tie, prefer the route we can vouch for)
5. shortest **travel time**
6. route id (so identical routes always sort the same way)

Miles are rounded to whole miles and average risk to 2 decimals before comparing, so a fraction of a mile can't outweigh a route that is much faster. The response includes a plain-English explanation of why the winner won, and notes any miles without a forecast. If every route has Severe or No travel miles, `delay_or_avoid` is set and the explanation advises delaying, while still naming the least risky option.

Code: `backend/apps/domain/ranking.py`.

## Assumptions and decisions

The brief leaves some details open. These are the choices made:

1. **"10 / 25 / 50 miles"** is a user-selectable checkpoint interval (default 25).
2. A checkpoint's risk applies to the miles halfway to its neighbours (clipped to the route).
3. A checkpoint's risk is the **worst of wind, rain and snow**, then load rules apply.
4. **Band edges** as described above.
5. **Truck timing.** Mapbox's driving profile is a car profile, so durations are multiplied by 1.15 (configurable). The UI says so.
6. **No travel ranks first**, ahead of Severe. This extends the brief's rule that wind >= 55 mph is No travel for any load.
7. **Unknown weather is a tie-break, not a penalty.** Ranking uses the data we have; the forecast-completeness criterion only decides ties before travel time. An incomplete route is labelled "Forecast incomplete", drawn grey and called out in the explanation. A stricter policy would penalise unknown miles; this one is documented and tested instead.
8. **Heatmap hours.** Hour 0 is the departure hour, and the slider covers the next 48 hours.
9. **Styling.** The UI uses plain CSS (one stylesheet with design tokens) rather than Tailwind, to keep the dependency list short. It could be migrated without touching any logic.
10. **Fewer than 3 routes.** If only one or two distinct routes exist, the app shows those and says so.

## Performance notes

- One batched weather request per analysis (50 locations per call, up to 4 calls in parallel), plus a per-cell cache. A cache outage degrades to uncached requests instead of failing.
- Directions: one retry on timeouts and 502/503/504, and a 25-second budget for fallback route requests so a request never outlives the 60-second server timeout.
- The heatmap is one request per analysis. Slider moves update one GeoJSON source locally, throttled to one update per animation frame; the map and route layers don't re-render.
- Route risk segments, checkpoints and bounds are memoized and only rebuilt when the analysis or selected route changes.
- Heatmap points are capped at 300 and route geometry at 5,000 vertices per route; responses are gzip-compressed.

## Security notes

- Debug mode is off unless `DJANGO_DEBUG=1`, and a secret key is required otherwise. Unexpected errors return JSON without internals outside development.
- Two Mapbox tokens: a server token that stays in the backend environment, and a public browser token. The frontend build fails if the browser token is a secret (`sk.`) one.
- CORS allows only the configured origins. Requests are rate limited (default 60/min per client) and input sizes are bounded.
- `.env` files are git-ignored; only `.env.example` files are committed.

## Deploying

**API on Render.** Create a Blueprint from this repo (`render.yaml`). Enter `MAPBOX_TOKEN` and `CORS_ORIGINS` (your Vercel URL) in the dashboard. Free instances sleep after inactivity, so open `/api/health/` a minute before a demo or submission.

**UI on Vercel.** Import the repo, set the root directory to `frontend`, and add `VITE_API_URL` (`https://<your-render-url>/api`) and `VITE_MAPBOX_TOKEN` (a public token restricted to your Vercel URL). Vite bakes these in at build time, so redeploy after changing them.

Without Redis, each gunicorn worker keeps its own weather cache. That's fine for a demo. Set `REDIS_URL` to share the cache.

## Known limitations

- **Routing is not truck-aware.** Mapbox's driving profile assumes car dimensions by default (its documentation lists `max_height`, `max_width` and `max_weight` parameters with car-sized defaults). This app does not collect truck dimensions or set those parameters, so routes may use roads a loaded truck cannot. Durations are scaled by a flat factor.
- ETAs don't include driver rest breaks, traffic or stops.
- The weather model resolution is about 7-11 miles, and wind uses sustained speed, so local gusts and terrain effects can be underestimated. Forecast skill falls with lead time.
- Mapbox does not always return three alternatives. The waypoint fallback helps, but some trips only have one sensible route.
- The map heatmap blends nearby points, so colours between points are an interpolation. Exact per-hour levels are in the slider ribbon and the checkpoint popups.
- Open-Meteo's free tier is for non-commercial use and rate limited.
- The integration with the live Mapbox and Open-Meteo services was tested with mocked responses and against their documentation; see the audit for what has and has not been verified live.

## Future work

- A truck-aware routing provider (or Mapbox vehicle dimensions) and hours-of-service breaks in the ETAs.
- Gust-based wind risk and road-surface or visibility conditions (fog, ice).
- Re-optimising the departure time: "leave 3 hours later to drop to Low".
- Saving trips and live re-checks while a trip is in progress.
- End-to-end browser tests (Playwright) against recorded API responses, including the map layers.
