import { describe, expect, it } from "vitest";
import { resolveResponsiveLayout } from "../../app/layout";
import { initialState, type AppState } from "../../state";
import { getThemeTokens } from "../../themes";
import { collectText, findById, requireElement } from "../../test-utils/tree";
import {
  LOADING_INDICATOR_ID,
  LOADING_LABEL_ID,
  LOADING_PRESENTATION,
  LoadingIndicatorView,
  selectLoadingKind,
  type LoadingKind,
} from "./index";

const tokens = getThemeTokens("opencode");
const wideLayout = resolveResponsiveLayout(100, 30);
const compactLayout = resolveResponsiveLayout(40, 14);

function stateWith(overrides: Partial<AppState>): AppState {
  return {
    ...initialState,
    connection: "connected",
    ...overrides,
  };
}

describe("selectLoadingKind", () => {
  it("derives connecting while awaiting hello", () => {
    expect(selectLoadingKind(initialState)).toBe("connecting");
    expect(
      selectLoadingKind({ ...initialState, status: "thinking" }),
    ).toBe("connecting");
  });

  it("maps connected agent statuses to loading labels", () => {
    const cases: Array<[string, LoadingKind | null]> = [
      ["thinking", "thinking"],
      ["responding", "streaming"],
      ["tool", "tool"],
      ["approval", "approval"],
      ["idle", null],
      ["error", null],
      ["cancelled", null],
      ["unknown", null],
    ];
    for (const [status, expected] of cases) {
      expect(selectLoadingKind(stateWith({ status }))).toBe(expected);
    }
  });

  it("shows no loading state while disconnected or in connection error", () => {
    expect(
      selectLoadingKind(
        stateWith({ connection: "disconnected", status: "thinking" }),
      ),
    ).toBeNull();
    expect(
      selectLoadingKind(stateWith({ connection: "error", status: "tool" })),
    ).toBeNull();
  });
});

describe("LoadingIndicatorView", () => {
  it("returns nothing when idle", () => {
    expect(
      LoadingIndicatorView({
        kind: null,
        tokens,
        layout: wideLayout,
      }),
    ).toBeNull();
  });

  it("renders a symbol, label, and theme tone for each loading kind", () => {
    const expected: Record<LoadingKind, string> = {
      connecting: "Connecting to backend…",
      thinking: "Thinking…",
      streaming: "Streaming response…",
      tool: "Running tool…",
      approval: "Waiting for approval…",
    };
    for (const kind of Object.keys(expected) as LoadingKind[]) {
      const tree = requireElement(
        LoadingIndicatorView({ kind, tokens, layout: wideLayout }),
      );
      const text = collectText(tree);
      const presentation = LOADING_PRESENTATION[kind];
      expect(findById(tree, LOADING_INDICATOR_ID)).toBeDefined();
      expect(text).toContain(presentation.symbol);
      expect(text).toContain(expected[kind]);
      const label = findById(tree, LOADING_LABEL_ID);
      expect(label?.props.fg).toBe(tokens[presentation.tone]);
      expect(label?.props.wrapMode).toBe("none");
    }
  });

  it("keeps the same status labels on compact terminals", () => {
    const tree = requireElement(
      LoadingIndicatorView({
        kind: "thinking",
        tokens,
        layout: compactLayout,
      }),
    );
    const text = collectText(tree);
    expect(text).toContain("Thinking…");
    expect(findById(tree, LOADING_LABEL_ID)?.props.truncate).toBe(true);
    expect(tree.props.width).toBe("100%");
  });
});
