import { describe, expect, it, vi } from "vitest";
import { resolveResponsiveLayout } from "../../app/layout";
import { applyEvent, initialState, type ToolActivity as ToolActivityModel } from "../../state";
import { getThemeTokens } from "../../themes";
import {
  collectText,
  findAll,
  findById,
  requireElement,
} from "../../test-utils/tree";
import {
  TOOL_ACTIVITY_EMPTY_ID,
  TOOL_ACTIVITY_HEADER_ID,
  TOOL_ACTIVITY_LIST_ID,
  TOOL_ACTIVITY_PANEL_ID,
  TOOL_STATUS_PRESENTATION,
  ToolActivityItemView,
  ToolActivityPanelView,
  summarizeToolActivities,
  toolActivityItemId,
  toolStatusPresentation,
  type ToolActivityTone,
} from "./index";

const tokens = getThemeTokens("opencode");
const wideLayout = resolveResponsiveLayout(100, 30);
const compactLayout = resolveResponsiveLayout(40, 14);

const activities: ToolActivityModel[] = [
  {
    id: "call-1",
    name: "read_file",
    summary: "Read parser.ts",
    target: "src/parser.ts",
    status: "completed",
    durationMs: 120,
  },
  {
    id: "call-2",
    name: "run_tests",
    summary: "Running test suite",
    target: "tests/",
    status: "running",
  },
];

function renderPanel(
  overrides: Partial<Parameters<typeof ToolActivityPanelView>[0]> = {},
) {
  return requireElement(
    ToolActivityPanelView({
      activities,
      tokens,
      layout: wideLayout,
      ...overrides,
    }),
  );
}

describe("tool activity helpers", () => {
  it("provides labels and symbols for every tool status", () => {
    for (const status of [
      "running",
      "completed",
      "failed",
      "denied",
      "blocked",
      "cancelled",
    ] as const) {
      const presentation = toolStatusPresentation(status);
      expect(presentation.symbol.length).toBeGreaterThan(0);
      expect(presentation.label).toBe(status);
      expect(presentation.tone).toBe(TOOL_STATUS_PRESENTATION[status].tone);
    }
  });

  it("summarizes counts and empty state", () => {
    expect(summarizeToolActivities([])).toBe("No tool activity yet");
    expect(summarizeToolActivities(activities)).toBe(
      "2 calls · 1 running · 1 completed",
    );
    expect(summarizeToolActivities(activities, true)).toBe("2 calls");
    expect(
      summarizeToolActivities([
        {
          id: "one",
          name: "read_file",
          summary: "one",
          status: "failed",
        },
      ]),
    ).toBe("1 call · 1 failed");
  });
});

describe("ToolActivityItemView", () => {
  it("renders status, name, target, duration, summary, and theme tokens", () => {
    const tree = requireElement(
      ToolActivityItemView({ activity: activities[0], tokens }),
    );
    const text = collectText(tree);
    expect(text).toContain("✓ completed");
    expect(text).toContain("read_file");
    expect(text).toContain("src/parser.ts");
    expect(text).toContain("120ms");
    expect(text).toContain("Read parser.ts");

    const spans = findAll(tree, (element) => element.props.fg === tokens.success);
    expect(spans.length).toBeGreaterThan(0);
  });

  it("renders all failure-class states with labels and symbols", () => {
    const cases = [
      ["failed", "✗ failed", "error"],
      ["denied", "⊘ denied", "warning"],
      ["blocked", "■ blocked", "warning"],
      ["cancelled", "– cancelled", "muted"],
      ["running", "◌ running", "tool"],
    ] as const;
    for (const [status, expected, tone] of cases) {
      const tree = requireElement(
        ToolActivityItemView({
          activity: {
            id: `id-${status}`,
            name: "tool",
            summary: `summary ${status}`,
            status,
          },
          tokens,
        }),
      );
      expect(collectText(tree)).toContain(expected);
      const spans = findAll(
        tree,
        (element) => element.props.fg === tokens[tone as ToolActivityTone],
      );
      expect(spans.length).toBeGreaterThan(0);
    }
  });

  it("bounds long summaries, targets, and names in wide and compact modes", () => {
    const longActivity: ToolActivityModel = {
      id: "long",
      name: "n".repeat(80),
      summary: "s".repeat(400),
      target: "t".repeat(200),
      status: "completed",
      durationMs: 1500,
    };
    for (const [layout, summaryLimit, targetLimit] of [
      [wideLayout, 120, 40],
      [compactLayout, 60, 18],
    ] as const) {
      const tree = requireElement(
        ToolActivityPanelView({
          activities: [longActivity],
          tokens,
          layout,
          expanded: true,
        }),
      );
      const item = findById(tree, toolActivityItemId("long"));
      expect(item).toBeDefined();
      const text = collectText(item);
      expect(text).not.toContain("s".repeat(summaryLimit + 1));
      expect(text).not.toContain("t".repeat(targetLimit + 1));
      expect(text).not.toContain("n".repeat(29));
      expect(text).toContain("…");
      expect(text).toContain("1.5s");
    }
  });

  it("omits duration when invalid or missing and handles empty summary", () => {
    const tree = requireElement(
      ToolActivityItemView({
        activity: {
          id: "bare",
          name: "tool",
          summary: "",
          status: "completed",
          durationMs: -5,
        },
        tokens,
      }),
    );
    const text = collectText(tree);
    expect(text).toContain("(no summary)");
    expect(text).not.toContain("ms");
    expect(text).not.toContain("s ·");
  });
});

describe("ToolActivityPanelView", () => {
  it("collapses to a summary header without listing entries", () => {
    const tree = renderPanel({ expanded: false });
    expect(findById(tree, TOOL_ACTIVITY_PANEL_ID)).toBeDefined();
    expect(findById(tree, TOOL_ACTIVITY_LIST_ID)).toBeUndefined();
    expect(findById(tree, toolActivityItemId("call-1"))).toBeUndefined();
    const text = collectText(tree);
    expect(text).toContain("▸");
    expect(text).toContain("Tool activity");
    expect(text).toContain("2 calls · 1 running · 1 completed");
    expect(text).toContain("expand");
    expect(tree.props.backgroundColor).toBe(tokens.panel);
    expect(tree.props.borderColor).toBe(tokens.panelBorder);
  });

  it("expands to all entries in order with bounded scrollbox height", () => {
    const tree = renderPanel({ expanded: true });
    expect(findById(tree, TOOL_ACTIVITY_LIST_ID)?.props.height).toBe(4);
    const items = findAll(
      tree,
      (element) =>
        typeof element.props.id === "string" &&
        element.props.id.startsWith("tool-activity-item-"),
    );
    expect(items.map((item) => item.props.id)).toEqual([
      "tool-activity-item-call-1",
      "tool-activity-item-call-2",
    ]);
    const text = collectText(tree);
    expect(text).toContain("✓ completed");
    expect(text).toContain("◌ running");
    expect(text).toContain("collapse");
  });

  it("shows an empty state when expanded with no activity", () => {
    const tree = renderPanel({ activities: [], expanded: true });
    const empty = findById(tree, TOOL_ACTIVITY_EMPTY_ID);
    expect(empty).toBeDefined();
    expect(collectText(empty)).toContain("No tool activity recorded yet.");
    expect(findById(tree, TOOL_ACTIVITY_LIST_ID)).toBeUndefined();
    expect(collectText(tree)).toContain("No tool activity yet");
  });

  it("invokes the toggle handler from the panel header", () => {
    const onToggle = vi.fn();
    const tree = requireElement(
      ToolActivityPanelView({
        activities,
        tokens,
        layout: wideLayout,
        expanded: false,
        onToggle,
      }),
    );
    const header = findById(tree, TOOL_ACTIVITY_HEADER_ID);
    expect(header).toBeDefined();
    const handler = header?.props.onMouseDown;
    expect(typeof handler).toBe("function");
    (handler as () => void)();
    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it("preserves entries through collapse/expand and live by-ID updates", () => {
    let state = initialState;
    state = applyEvent(state, 0, {
      type: "tool_start",
      id: "t1",
      name: "read_file",
      summary: "Opening file",
      target: "a.ts",
    });
    state = applyEvent(state, 1, {
      type: "tool_start",
      id: "t2",
      name: "grep",
      summary: "Searching",
    });
    state = applyEvent(state, 2, {
      type: "tool_update",
      id: "t1",
      summary: "Read 10 lines",
    });
    state = applyEvent(state, 3, {
      type: "tool_end",
      id: "t2",
      summary: "Search complete",
      success: false,
      outcome: "denied",
    });

    const collapsed = requireElement(
      ToolActivityPanelView({
        activities: state.toolActivities,
        tokens,
        layout: wideLayout,
        expanded: false,
      }),
    );
    expect(findById(collapsed, toolActivityItemId("t1"))).toBeUndefined();

    const expanded = requireElement(
      ToolActivityPanelView({
        activities: state.toolActivities,
        tokens,
        layout: wideLayout,
        expanded: true,
      }),
    );
    const items = findAll(
      expanded,
      (element) =>
        typeof element.props.id === "string" &&
        element.props.id.startsWith("tool-activity-item-"),
    );
    expect(items.map((item) => item.props.id)).toEqual([
      "tool-activity-item-t1",
      "tool-activity-item-t2",
    ]);
    const text = collectText(expanded);
    expect(text).toContain("Read 10 lines");
    expect(text).toContain("⊘ denied");
    expect(text).toContain("a.ts");
  });

  it("uses a bounded compact scrollbox height on narrow terminals", () => {
    const many: ToolActivityModel[] = Array.from({ length: 6 }, (_, index) => ({
      id: `call-${index}`,
      name: "tool",
      summary: `summary ${index}`,
      status: "completed",
    }));
    const wideTree = renderPanel({ activities: many, expanded: true });
    const compactTree = renderPanel({
      activities: many,
      expanded: true,
      layout: compactLayout,
    });
    expect(findById(wideTree, TOOL_ACTIVITY_LIST_ID)?.props.height).toBe(8);
    expect(findById(compactTree, TOOL_ACTIVITY_LIST_ID)?.props.height).toBe(4);
    expect(compactTree.props.width).toBe("100%");
  });
});
