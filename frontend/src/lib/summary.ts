import type { LevelName, RouteSummary } from "../api/types";
import { LEVELS, UNKNOWN_COLOR } from "./risk";

export interface BarSegment {
  key: LevelName | "unknown";
  label: string;
  color: string;
  miles: number;
  pct: number; // share of the route, 0..100
}

/**
 * The segments of a route's risk bar, in severity order, with miles that have no forecast shown
 * in grey at the end. Miles with no forecast are never folded into "low".
 */
export function barSegments(s: Pick<RouteSummary, "miles_by_level" | "unknown_miles" | "distance_mi">): BarSegment[] {
  const total =
    LEVELS.reduce((sum, l) => sum + s.miles_by_level[l.key], 0) + s.unknown_miles || s.distance_mi || 1;
  const segs: BarSegment[] = LEVELS.map((l) => ({
    key: l.key, label: l.label.toLowerCase(), color: l.color, miles: s.miles_by_level[l.key],
    pct: (s.miles_by_level[l.key] / total) * 100,
  }));
  segs.push({ key: "unknown", label: "no forecast", color: UNKNOWN_COLOR, miles: s.unknown_miles,
              pct: (s.unknown_miles / total) * 100 });
  return segs.filter((x) => x.miles > 0);
}
