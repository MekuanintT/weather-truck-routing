import type { LevelName, SafetyStatus } from "../api/types";

export interface LevelInfo {
  value: number;
  key: LevelName;
  label: string;
  color: string;
}

/** Order matters: index === risk value from the backend. */
export const LEVELS: LevelInfo[] = [
  { value: 0, key: "low", label: "Low", color: "#3c9a5f" },
  { value: 1, key: "moderate", label: "Moderate", color: "#e0b53a" },
  { value: 2, key: "high", label: "High", color: "#ee8a2e" },
  { value: 3, key: "severe", label: "Severe", color: "#d03f30" },
  { value: 4, key: "no_travel", label: "No travel", color: "#7a1020" },
];

export const UNKNOWN_COLOR = "#9aa6ad";
export const UNKNOWN_LEVEL = -1;

export const levelColor = (level: number) => LEVELS[level]?.color ?? UNKNOWN_COLOR;
export const levelLabel = (level: number) => LEVELS[level]?.label ?? "Unknown";
export const levelByName = (name: LevelName) => LEVELS.find((l) => l.key === name)!;

/** Checkpoints beyond the forecast horizon have no weather, so they draw as unknown. */
export const effectiveLevel = (c: { level: number; forecast_available: boolean }) =>
  c.forecast_available ? c.level : UNKNOWN_LEVEL;

/** One identity colour per route, chosen to be distinct from every risk colour. */
export const ROUTE_COLORS: Record<string, string> = { A: "#2563eb", B: "#7c3aed", C: "#0891b2" };
export const routeColor = (id: string) => ROUTE_COLORS[id] ?? "#475569";

/** Safety status names the worst condition a route contains; its colour is that level's colour. */
export const SAFETY: Record<SafetyStatus, { label: string; level: number }> = {
  clear: { label: "Clear", level: 0 },
  acceptable: { label: "Acceptable", level: 1 },
  caution: { label: "Use caution", level: 2 },
  dangerous: { label: "Dangerous", level: 3 },
  no_travel: { label: "Do not travel", level: 4 },
  unverified: { label: "Forecast incomplete", level: UNKNOWN_LEVEL },
};

/** Mapbox secret tokens start with "sk."; only public "pk." tokens may be shipped to a browser. */
export const isSecretMapboxToken = (token: string) => token.trim().startsWith("sk.");
