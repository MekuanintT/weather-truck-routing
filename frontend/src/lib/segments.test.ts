import { describe, expect, it } from "vitest";
import type { Checkpoint, Route } from "../api/types";
import { checkpointsGeoJSON, cumulativeMiles, haversineMi, riskSegments, routesBounds } from "./segments";

const cp = (mile: number, level: number, forecast_available = true): Checkpoint => ({
  mile, lat: 40, lon: -105 + mile / 53, eta: "2026-12-07T08:00:00+00:00", wind_mph: 5, rain_in_hr: 0, snow_in_hr: 0,
  level, level_name: "low", components: {}, escalated_by_load: false, forecast_available,
});

/** ~100 mile west-east line with 101 vertices. */
function route(levels: number[], unknownAt: number[] = []): Route {
  const coords: [number, number][] = Array.from({ length: 101 }, (_, i) => [-105 + i / 53, 40]); // ~1 mi apart
  const total = 100;
  const checkpoints = levels.map((l, i) => cp((i * total) / (levels.length - 1), l, !unknownAt.includes(i)));
  return {
    id: "A", label: "Route A", geometry: { type: "LineString", coordinates: coords }, checkpoints,
    summary: { distance_mi: total, duration_s: 6000, depart: "", eta: "", avg_risk: 0, forecast_complete: true,
      severe_miles: 0, high_miles: 0, unknown_miles: 0, safety_status: "clear", has_no_travel: false,
      miles_by_level: { low: 0, moderate: 0, high: 0, severe: 0, no_travel: 0 } },
  };
}

describe("cumulativeMiles", () => {
  it("scales to the reported total", () => {
    const coords: [number, number][] = [[-105, 40], [-104, 40], [-103, 40]];
    const cum = cumulativeMiles(coords, 200);
    expect(cum[0]).toBe(0);
    expect(cum[2]).toBeCloseTo(200);
    expect(cum[1]).toBeCloseTo(100, 0);
  });
  it("matches a known distance", () => {
    expect(haversineMi([-104.99, 39.74], [-87.63, 41.88])).toBeGreaterThan(900);
  });
});

describe("riskSegments", () => {
  it("groups consecutive vertices of equal risk and keeps the line continuous", () => {
    const fc = riskSegments(route([0, 3, 3, 0]));
    expect(fc.features.map((f) => f.properties.level)).toEqual([0, 3, 0]);
    for (let i = 1; i < fc.features.length; i++) {
      const prev = fc.features[i - 1].geometry.coordinates;
      expect(fc.features[i].geometry.coordinates[0]).toEqual(prev[prev.length - 1]);
    }
  });

  it("colours the miles each checkpoint owns (halfway to its neighbours)", () => {
    // checkpoints at miles 0, 50, 100 with levels 0, 4, 0 -> level 4 owns miles 25..75
    const r = route([0, 4, 0]);
    const fc = riskSegments(r);
    const miles = cumulativeMiles(r.geometry.coordinates, 100);
    const coords = r.geometry.coordinates;
    const severe = fc.features.find((f) => f.properties.level === 4)!.geometry.coordinates;
    const mileOf = (pt: [number, number]) => miles[coords.findIndex((c) => c[0] === pt[0] && c[1] === pt[1])];
    expect(mileOf(severe[0] as [number, number])).toBeCloseTo(25, 0);
    expect(mileOf(severe[severe.length - 1] as [number, number])).toBeCloseTo(75, 0);
  });

  it("marks checkpoints without a forecast as unknown (-1)", () => {
    const fc = riskSegments(route([0, 2, 0], [1]));
    expect(fc.features.some((f) => f.properties.level === -1)).toBe(true);
    expect(fc.features.some((f) => f.properties.level === 2)).toBe(false);
  });

  it("returns a single feature when risk never changes", () => {
    expect(riskSegments(route([1, 1, 1])).features).toHaveLength(1);
  });
});

describe("geojson helpers", () => {
  it("emits one checkpoint feature per checkpoint with route ids", () => {
    const fc = checkpointsGeoJSON([route([0, 1, 2])]);
    expect(fc.features).toHaveLength(3);
    expect(fc.features[2].properties).toEqual({ routeId: "A", idx: 2, level: 2 });
  });
  it("computes bounds across routes", () => {
    const b = routesBounds([route([0, 0])])!;
    expect(b[0][0]).toBeLessThan(b[1][0]);
    expect(routesBounds([])).toBeNull();
  });
});
