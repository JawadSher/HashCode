import { describe, expect, it } from "vitest";
import { isAtBottom, nextStickState } from "./useScroll";

describe("conversation scroll model", () => {
  it("detects bottom with a small tolerance", () => {
    expect(isAtBottom({ offset: 99, viewportSize: 10, contentSize: 109 })).toBe(
      true,
    );
    expect(isAtBottom({ offset: 90, viewportSize: 10, contentSize: 109 })).toBe(
      false,
    );
  });

  it("unsticks on scroll-up and resticks on bottom/end", () => {
    const position = { offset: 80, viewportSize: 10, contentSize: 100 };
    expect(nextStickState(true, position, "scroll-up")).toBe(false);
    expect(nextStickState(false, position, "bottom")).toBe(true);
    expect(
      nextStickState(true, { offset: 90, viewportSize: 10, contentSize: 100 }, "scroll-down"),
    ).toBe(true);
  });

  it("keeps the current stick state for new content until the edge changes", () => {
    expect(
      nextStickState(true, { offset: 90, viewportSize: 10, contentSize: 100 }, "new-content"),
    ).toBe(true);
    expect(
      nextStickState(false, { offset: 90, viewportSize: 10, contentSize: 100 }, "new-content"),
    ).toBe(false);
  });
});
