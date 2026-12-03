import { describe, expect, it } from "vitest";

import { formatLatency, formatTimestamp, formatUptime } from "./format";

describe("formatLatency", () => {
  it("handles missing values", () => {
    expect(formatLatency(null)).toBe("n/a");
    expect(formatLatency(undefined)).toBe("n/a");
  });

  it("formats sub-millisecond values", () => {
    expect(formatLatency(0.4)).toBe("<1 ms");
  });

  it("uses one decimal below ten milliseconds", () => {
    expect(formatLatency(1.28)).toBe("1.3 ms");
  });

  it("rounds larger values", () => {
    expect(formatLatency(12.6)).toBe("13 ms");
  });
});

describe("formatUptime", () => {
  it("handles missing values", () => {
    expect(formatUptime(null)).toBe("n/a");
  });

  it("formats seconds, minutes, hours and days", () => {
    expect(formatUptime(45)).toBe("45s");
    expect(formatUptime(125)).toBe("2m");
    expect(formatUptime(3_725)).toBe("1h 2m");
    expect(formatUptime(90_000)).toBe("1d 1h");
  });
});

describe("formatTimestamp", () => {
  it("returns n/a for invalid input", () => {
    expect(formatTimestamp("not-a-date")).toBe("n/a");
    expect(formatTimestamp(null)).toBe("n/a");
  });

  it("formats a valid ISO timestamp", () => {
    expect(formatTimestamp("2026-01-02T03:04:05Z")).not.toBe("n/a");
  });
});
