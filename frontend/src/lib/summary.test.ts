import { describe, expect, it } from "vitest";
import { UNKNOWN_COLOR } from "./risk";
import { barSegments } from "./summary";

const miles = (o: Partial<Record<"low" | "moderate" | "high" | "severe" | "no_travel", number>>) =>
  ({ low: 0, moderate: 0, high: 0, severe: 0, no_travel: 0, ...o });

describe("barSegments", () => {
  it("covers the whole route and never hides unknown miles inside 'low'", () => {
    const segs = barSegments({ miles_by_level: miles({ low: 40, high: 10 }), unknown_miles: 50, distance_mi: 100 });
    expect(segs.map((s) => s.key)).toEqual(["low", "high", "unknown"]);
    expect(segs.reduce((a, s) => a + s.pct, 0)).toBeCloseTo(100);
    const unknown = segs.find((s) => s.key === "unknown")!;
    expect(unknown.color).toBe(UNKNOWN_COLOR);
    expect(unknown.pct).toBeCloseTo(50);
  });

  it("omits empty levels and orders by severity", () => {
    const segs = barSegments({ miles_by_level: miles({ severe: 5, low: 95 }), unknown_miles: 0, distance_mi: 100 });
    expect(segs.map((s) => s.key)).toEqual(["low", "severe"]);
  });

  it("copes with an all-unknown route", () => {
    const segs = barSegments({ miles_by_level: miles({}), unknown_miles: 120, distance_mi: 120 });
    expect(segs).toHaveLength(1);
    expect(segs[0].pct).toBeCloseTo(100);
  });
});
