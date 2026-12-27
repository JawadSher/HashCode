import { describe, expect, it, vi } from "vitest";
import { resolveResponsiveLayout } from "../../app/layout";
import type { AppError } from "../../state";
import { getThemeTokens } from "../../themes";
import { collectText, findById, requireElement } from "../../test-utils/tree";
import {
  ERROR_BANNER_ID,
  ERROR_DISMISS_ID,
  ERROR_MESSAGE_ID,
  ErrorBannerView,
  errorSourceLabel,
} from "./index";

const tokens = getThemeTokens("opencode");
const wideLayout = resolveResponsiveLayout(100, 30);
const compactLayout = resolveResponsiveLayout(40, 14);

describe("ErrorBannerView", () => {
  it("returns nothing without an error", () => {
    expect(
      ErrorBannerView({
        error: null,
        tokens,
        layout: wideLayout,
      }),
    ).toBeNull();
  });

  it("renders connection, protocol, and backend errors with labels", () => {
    for (const source of ["connection", "protocol", "backend"] as const) {
      const error: AppError = {
        id: `error-${source}`,
        source,
        message: `${source} failed`,
        code: `${source.toUpperCase()}_CODE`,
        detail: `${source} detail`,
      };
      const tree = requireElement(
        ErrorBannerView({ error, tokens, layout: wideLayout }),
      );
      const text = collectText(tree);
      expect(findById(tree, ERROR_BANNER_ID)).toBeDefined();
      expect(text).toContain(`✗ ${errorSourceLabel(source)}`);
      expect(text).toContain(`${source} failed`);
      expect(text).toContain(`${source.toUpperCase()}_CODE`);
      expect(text).toContain(`${source} detail`);
      expect(tree.props.borderColor).toBe(tokens.error);
      expect(tree.props.backgroundColor).toBe(tokens.panel);
    }
  });

  it("falls back to a readable message for empty error text", () => {
    const tree = requireElement(
      ErrorBannerView({
        error: { id: "empty", source: "backend", message: "" },
        tokens,
        layout: wideLayout,
      }),
    );
    expect(collectText(findById(tree, ERROR_MESSAGE_ID))).toBe("Unknown error");
  });

  it("bounds long messages, codes, and details in wide and compact modes", () => {
    const error: AppError = {
      id: "long",
      source: "protocol",
      message: "m".repeat(500),
      code: "c".repeat(80),
      detail: "d".repeat(400),
    };
    for (const [layout, messageLimit, detailLimit] of [
      [wideLayout, 240, 160],
      [compactLayout, 96, 72],
    ] as const) {
      const tree = requireElement(
        ErrorBannerView({ error, tokens, layout }),
      );
      const text = collectText(tree);
      expect(text).not.toContain("m".repeat(messageLimit + 1));
      expect(text).not.toContain("d".repeat(detailLimit + 1));
      expect(text).not.toContain("c".repeat(25));
      expect(text).toContain("…");
      expect(collectText(findById(tree, ERROR_MESSAGE_ID)).length).toBeLessThanOrEqual(
        messageLimit,
      );
      if (layout.compact) {
        expect(findById(tree, "error-detail")).toBeUndefined();
        expect(findById(tree, ERROR_MESSAGE_ID)?.props.wrapMode).toBe("none");
      } else {
        expect(collectText(findById(tree, "error-detail")).length).toBeLessThanOrEqual(
          detailLimit,
        );
      }
    }
  });

  it("renders an optional dismiss affordance and invokes its callback", () => {
    const onDismiss = vi.fn();
    const error: AppError = {
      id: "dismissme",
      source: "backend",
      message: "recoverable",
    };
    const tree = requireElement(
      ErrorBannerView({
        error,
        tokens,
        layout: wideLayout,
        onDismiss,
      }),
    );
    const dismiss = findById(tree, ERROR_DISMISS_ID);
    expect(dismiss).toBeDefined();
    expect(collectText(dismiss)).toContain("dismiss");
    (dismiss?.props.onMouseDown as () => void)();
    expect(onDismiss).toHaveBeenCalledTimes(1);

    const withoutDismiss = requireElement(
      ErrorBannerView({ error, tokens, layout: wideLayout }),
    );
    expect(findById(withoutDismiss, ERROR_DISMISS_ID)).toBeUndefined();
    expect(collectText(withoutDismiss)).not.toContain("dismiss");
  });
});
