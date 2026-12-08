import type { Feature, FeatureCollection, LineString, Point } from "geojson";
import type { Checkpoint, Route } from "../api/types";
import { effectiveLevel } from "./risk";

type LonLat = [number, number];

const R_MI = 3958.8;
export function haversineMi(a: LonLat, b: LonLat): number {
  const rad = Math.PI / 180;
  const dLat = (b[1] - a[1]) * rad;
  const dLon = (b[0] - a[0]) * rad;
  const h =
    Math.sin(dLat / 2) ** 2 + Math.cos(a[1] * rad) * Math.cos(b[1] * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * R_MI * Math.asin(Math.sqrt(h));
}

/** Cumulative miles at each vertex, scaled so the last value equals the route's reported distance. */
export function cumulativeMiles(coords: LonLat[], totalMi: number): number[] {
  const cum = [0];
  for (let i = 1; i < coords.length; i++) cum.push(cum[i - 1] + haversineMi(coords[i - 1], coords[i]));
  const last = cum[cum.length - 1];
  const scale = last > 0 ? totalMi / last : 1;
  return cum.map((d) => d * scale);
}

/**
 * Split a route into runs of constant risk. Each checkpoint owns the miles halfway to its
 * neighbours, the same rule the backend uses for mile accounting, so the colours on the
 * map always agree with the "miles by risk" numbers in the route cards.
 */
export function riskSegments(route: Route): FeatureCollection<LineString, { level: number }> {
  const coords = route.geometry.coordinates;
  const cps = route.checkpoints;
  const cum = cumulativeMiles(coords, route.summary.distance_mi);
  const upper = cps.map((c, i) => (i === cps.length - 1 ? Infinity : (c.mile + cps[i + 1].mile) / 2));

  const features: Feature<LineString, { level: number }>[] = [];
  let owner = 0;
  let current: { level: number; pts: LonLat[] } | null = null;
  const flush = () => {
    if (current && current.pts.length > 1) {
      features.push({
        type: "Feature",
        properties: { level: current.level },
        geometry: { type: "LineString", coordinates: current.pts },
      });
    }
  };

  for (let k = 0; k < coords.length - 1; k++) {
    const mid = (cum[k] + cum[k + 1]) / 2;
    while (owner < cps.length - 1 && mid > upper[owner]) owner++;
    const level = effectiveLevel(cps[owner]);
    if (current && current.level === level) {
      current.pts.push(coords[k + 1]);
    } else {
      flush();
      current = { level, pts: [coords[k], coords[k + 1]] };
    }
  }
  flush();
  return { type: "FeatureCollection", features };
}

export function routesGeoJSON(routes: Route[]): FeatureCollection<LineString, { id: string }> {
  return {
    type: "FeatureCollection",
    features: routes.map((r) => ({
      type: "Feature",
      properties: { id: r.id },
      geometry: { type: "LineString", coordinates: r.geometry.coordinates },
    })),
  };
}

export type CheckpointProps = { routeId: string; idx: number; level: number };

export function checkpointsGeoJSON(routes: Route[]): FeatureCollection<Point, CheckpointProps> {
  const features: Feature<Point, CheckpointProps>[] = [];
  for (const r of routes) {
    r.checkpoints.forEach((c: Checkpoint, idx) =>
      features.push({
        type: "Feature",
        properties: { routeId: r.id, idx, level: effectiveLevel(c) },
        geometry: { type: "Point", coordinates: [c.lon, c.lat] },
      }),
    );
  }
  return { type: "FeatureCollection", features };
}

export function routesBounds(routes: Route[]): [LonLat, LonLat] | null {
  let minLon = Infinity, minLat = Infinity, maxLon = -Infinity, maxLat = -Infinity;
  for (const r of routes) {
    for (const [lon, lat] of r.geometry.coordinates) {
      if (lon < minLon) minLon = lon;
      if (lon > maxLon) maxLon = lon;
      if (lat < minLat) minLat = lat;
      if (lat > maxLat) maxLat = lat;
    }
  }
  return Number.isFinite(minLon) ? [[minLon, minLat], [maxLon, maxLat]] : null;
}
