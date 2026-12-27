import { describe, expect, it } from "vitest";
import {
  formatDuration,
  normalizeSingleLine,
  truncateDisplayText,
} from "./display";

describe("display utilities", () => {
  it("normalizes control characters to a bounded single line", () => {
    expect(normalizeSingleLine("  hello\n\tworld\u0000  ")).toBe("hello world");
    expect(normalizeSingleLine("\n\n")).toBe("");
  });

  it("truncates display text with an ellipsis at exact bounds", () => {
    expect(truncateDisplayText("short", 10)).toBe("short");
    expect(truncateDisplayText("abcdef", 4)).toBe("abc…");
    expect(truncateDisplayText("abcdef", 1)).toBe("…");
    expect(truncateDisplayText("a\nb\nc", 5)).toBe("a b c");
    expect(Array.from(truncateDisplayText("x".repeat(500), 120))).toHaveLength(
      120,
    );
  });

  it("formats optional durations and ignores invalid values", () => {
    expect(formatDuration(undefined)).toBeNull();
    expect(formatDuration(-1)).toBeNull();
    expect(formatDuration(Number.NaN)).toBeNull();
    expect(formatDuration(0)).toBe("0ms");
    expect(formatDuration(750)).toBe("750ms");
    expect(formatDuration(1500)).toBe("1.5s");
    expect(formatDuration(12_400)).toBe("12s");
    expect(formatDuration(65_000)).toBe("1m 5s");
    expect(formatDuration(120_000)).toBe("2m");
  });
});
