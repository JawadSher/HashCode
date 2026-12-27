import { describe, expect, it } from "vitest";
import { resolveResponsiveLayout } from "../../app/layout";
import { initialState, type AppState, type ConnectionStatus } from "../../state";
import { getThemeTokens } from "../../themes";
import { collectText, findById, requireElement } from "../../test-utils/tree";
import {
  CONNECTION_PRESENTATION,
  STATUS_BAR_DETAIL_ID,
  STATUS_BAR_ID,
  STATUS_BAR_MAIN_ID,
  StatusBarView,
  buildStatusBarModel,
  connectionPresentation,
  statusToneColor,
  truncateSessionId,
  turnPresentation,
} from "./index";

const tokens = getThemeTokens("opencode");
const wideLayout = resolveResponsiveLayout(100, 30);
const compactLayout = resolveResponsiveLayout(40, 14);

const populatedState: AppState = {
  ...initialState,
  connection: "connected",
  model: "llama-3.3",
  provider: "groq",
  mode: "build",
  sessionId: "abc123def456ghi789",
  cwd: "D:/projects/demo",
  status: "responding",
  detail: "Reviewing parser changes",
};

function render(state: AppState, layout = wideLayout) {
  return requireElement(StatusBarView({ state, tokens, layout }));
}

describe("status bar helpers", () => {
  it("maps every connection state to symbols, labels, and tones", () => {
    const statuses: ConnectionStatus[] = [
      "connecting",
      "connected",
      "disconnected",
      "error",
    ];
    for (const status of statuses) {
      const presentation = connectionPresentation(status);
      expect(presentation).toEqual(CONNECTION_PRESENTATION[status]);
      expect(presentation.symbol.length).toBeGreaterThan(0);
      expect(presentation.label.length).toBeGreaterThan(0);
      expect(statusToneColor(tokens, presentation.tone)).toBe(
        tokens[presentation.tone],
      );
    }
    expect(connectionPresentation("connected").label).toBe("connected");
    expect(connectionPresentation("error").symbol).toBe("✗");
  });

  it("maps agent turn states and unknown statuses to labeled presentations", () => {
    expect(turnPresentation("idle")).toMatchObject({
      label: "idle",
      symbol: "■",
    });
    expect(turnPresentation("thinking")).toMatchObject({
      label: "thinking",
      symbol: "…",
    });
    expect(turnPresentation("responding")).toMatchObject({
      label: "responding",
      tone: "accent",
    });
    expect(turnPresentation("tool")).toMatchObject({ label: "tool", tone: "tool" });
    expect(turnPresentation("approval")).toMatchObject({
      label: "approval",
      tone: "approval",
    });
    expect(turnPresentation("error")).toMatchObject({
      label: "error",
      tone: "error",
    });
    expect(turnPresentation("cancelled")).toMatchObject({
      label: "cancelled",
      tone: "muted",
    });
    const unknown = turnPresentation("x".repeat(80));
    expect(unknown.label.length).toBeLessThanOrEqual(16);
    expect(unknown.label).toContain("…");
  });

  it("truncates session IDs and handles empty sessions", () => {
    expect(truncateSessionId("", 12)).toBe("session loading");
    expect(truncateSessionId("short", 12)).toBe("short");
    expect(truncateSessionId("abc123def456ghi789", 12)).toBe("abc123def45…");
  });

  it("builds a bounded model for wide and compact layouts", () => {
    const wide = buildStatusBarModel(populatedState, wideLayout);
    expect(wide.model).toBe("llama-3.3");
    expect(wide.provider).toBe("groq");
    expect(wide.mode).toBe("build");
    expect(wide.session).toBe("abc123def45…");
    expect(wide.detail).toBe("Reviewing parser changes");

    const compact = buildStatusBarModel(populatedState, compactLayout);
    expect(compact.session).toBe("abc123d…");
    expect(compact.detail.length).toBeLessThanOrEqual(48);

    const long = buildStatusBarModel(
      {
        ...populatedState,
        detail: "d".repeat(300),
        model: "m".repeat(100),
        provider: "p".repeat(100),
        mode: "o".repeat(100),
      },
      wideLayout,
    );
    expect(long.detail.length).toBeLessThanOrEqual(80);
    expect(long.model.length).toBeLessThanOrEqual(24);
    expect(long.provider.length).toBeLessThanOrEqual(20);
    expect(long.mode.length).toBeLessThanOrEqual(16);
  });
});

describe("StatusBarView", () => {
  it("renders connection/turn, mode, model/provider, session, and detail on wide terminals", () => {
    const tree = render(populatedState);
    expect(findById(tree, STATUS_BAR_ID)).toBeDefined();
    expect(findById(tree, STATUS_BAR_MAIN_ID)).toBeDefined();
    const text = collectText(tree);

    expect(text).toContain("● connected");
    expect(text).toContain("› responding");
    expect(text).toContain("build");
    expect(text).toContain("groq / llama-3.3");
    expect(text).toContain("abc123def45…");
    expect(text).toContain("Reviewing parser changes");
    expect(tree.props.borderColor).toBe(tokens.border);
    expect(findById(tree, "status-bar-metadata")).toBeDefined();
  });

  it("uses fallback labels for initial state", () => {
    const tree = render(initialState);
    const text = collectText(tree);
    expect(text).toContain("◌ connecting");
    expect(text).toContain("■ idle");
    expect(text).toContain("model loading");
    expect(text).toContain("provider loading");
    expect(text).toContain("session loading");
    expect(text).toContain("Ready");
  });

  it("hides metadata and keeps essential state/detail on compact terminals", () => {
    const tree = render(populatedState, compactLayout);
    const text = collectText(tree);
    expect(text).toContain("● connected");
    expect(text).toContain("› responding");
    expect(text).toContain("build");
    expect(text).toContain("Reviewing parser changes");
    expect(text).not.toContain("groq");
    expect(text).not.toContain("llama-3.3");
    expect(text).not.toContain("session");
    expect(findById(tree, "status-bar-metadata")).toBeUndefined();
    expect(findById(tree, STATUS_BAR_DETAIL_ID)?.props.wrapMode).toBe("none");
  });

  it("reflects connection errors and truncated detail without color-only cues", () => {
    const tree = render({
      ...populatedState,
      connection: "error",
      status: "error",
      detail: "e".repeat(200),
    });
    const text = collectText(tree);
    expect(text).toContain("✗ error");
    expect(text).toContain("✗ error ·");
    expect(text).toContain("…");
    const detail = findById(tree, STATUS_BAR_DETAIL_ID);
    expect(detail).toBeDefined();
    expect(collectText(detail).length).toBeLessThanOrEqual(80);
  });
});
