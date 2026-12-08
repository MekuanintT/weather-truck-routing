# Dark Weather Intelligence UI

The frontend has been restyled around the supplied cinematic weather-monitoring reference.

## What changed
- Switched the Mapbox basemap from `light-v11` to `dark-v11`.
- Added a cohesive dark command-center theme to the existing React components.
- Restyled navigation, trip form, route alternatives, risk indicators, map controls, legend, forecast timeline, and checkpoint popups.
- Added responsive layouts for desktop, tablet, and mobile breakpoints (including 320px).
- Added reduced-motion handling and dark-theme focus states.

## What was preserved
- Existing React component architecture and API contracts.
- Existing Mapbox route geometry, checkpoint layers, risk segments, and weather heatmap.
- Existing backend and risk/ranking logic.

## Run locally
From `frontend/`:
```bash
npm ci
cp .env.example .env
# Set VITE_MAPBOX_TOKEN in .env
npm run dev
```

Run the production checks:
```bash
npm test
npm run build
```

The map requires a valid Mapbox public token. The backend still requires its configured server-side API credentials. The responsive styling has been added in source CSS; run a fresh production build before deployment.
