import { describe, expect, it } from "vitest";
import { defaultDeparture, formatDuration, formatMiles, toLocalInputValue } from "./format";

describe("format", () => {
  it("formats durations", () => {
    expect(formatDuration(59 * 60)).toBe("59 min");
    expect(formatDuration(3600)).toBe("1 h");
    expect(formatDuration(5 * 3600 + 12 * 60 + 20)).toBe("5 h 12 min");
  });
  it("formats miles", () => expect(formatMiles(1234.4)).toBe(`${(1234).toLocaleString()} mi`));
  it("builds a datetime-local value in local time", () => {
    expect(toLocalInputValue(new Date(2026, 11, 7, 8, 5))).toBe("2026-12-07T08:05");
  });
  it("defaults departure to the next full hour", () => {
    expect(defaultDeparture(new Date(2026, 11, 7, 8, 40))).toBe("2026-12-07T09:00");
  });
});
