import { describe, expect, it } from "vitest";
import { LEVELS, ROUTE_COLORS, SAFETY, UNKNOWN_COLOR, effectiveLevel, levelColor, routeColor } from "./risk";

const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const distance = (a: string, b: string) => Math.hypot(...rgb(a).map((v, i) => v - rgb(b)[i]));

describe("risk colours", () => {
  it("indexes levels by their backend value", () => {
    LEVELS.forEach((l, i) => expect(l.value).toBe(i));
  });

  it("uses dark red for no travel, distinct from severe red", () => {
    const [r, g] = rgb(levelColor(4));
    expect(r).toBeGreaterThan(g * 3);
    expect(r).toBeLessThan(160);
    expect(distance(levelColor(3), levelColor(4))).toBeGreaterThan(80);
  });

  it("keeps route identity colours distinguishable from every risk colour", () => {
    for (const id of Object.keys(ROUTE_COLORS)) {
      for (const color of [...LEVELS.map((l) => l.color), UNKNOWN_COLOR]) {
        expect(distance(routeColor(id), color)).toBeGreaterThan(60);
      }
    }
  });

  it("gives every route its own colour", () => {
    expect(new Set(Object.values(ROUTE_COLORS)).size).toBe(Object.keys(ROUTE_COLORS).length);
  });

  it("maps every safety status to a real risk level, except unverified which is explicitly unknown", () => {
    for (const [status, s] of Object.entries(SAFETY)) {
      if (status === "unverified") expect(s.level).toBe(-1);
      else expect(LEVELS[s.level]).toBeDefined();
    }
  });

  it("treats checkpoints without a forecast as unknown", () => {
    expect(effectiveLevel({ level: 2, forecast_available: false })).toBe(-1);
    expect(effectiveLevel({ level: 2, forecast_available: true })).toBe(2);
  });
});

describe("secret token guard and unverified status", () => {
  it("rejects secret Mapbox tokens but accepts public ones", async () => {
    const { isSecretMapboxToken } = await import("./risk");
    expect(isSecretMapboxToken("sk.eyJabc")).toBe(true);
    expect(isSecretMapboxToken("  sk.abc")).toBe(true);
    expect(isSecretMapboxToken("pk.eyJabc")).toBe(false);
  });

  it("shows an incomplete forecast in the unknown colour, never as a risk colour", () => {
    expect(levelColor(SAFETY.unverified.level)).toBe(UNKNOWN_COLOR);
    expect(SAFETY.unverified.label).toMatch(/incomplete/i);
  });
});
