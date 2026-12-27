import { useCallback, useMemo, useState } from "react";
import { useTerminalDimensions } from "@opentui/react";
import { resolveResponsiveLayout, type ResponsiveLayout } from "../../app/layout";
import type { AppState, ToolActivity, ToolActivityStatus } from "../../state";
import { useTheme } from "../../themes";
import type { ThemeTokens } from "../../themes/tokens";
import { formatDuration, truncateDisplayText } from "../../utils/display";

export const TOOL_ACTIVITY_PANEL_ID = "tool-activity-panel";
export const TOOL_ACTIVITY_HEADER_ID = "tool-activity-header";
export const TOOL_ACTIVITY_LIST_ID = "tool-activity-list";
export const TOOL_ACTIVITY_EMPTY_ID = "tool-activity-empty";

export type ToolActivityTone =
  | "tool"
  | "success"
  | "error"
  | "warning"
  | "muted";

export type ToolActivityStatusPresentation = {
  symbol: string;
  label: string;
  tone: ToolActivityTone;
};

const STATUS_ORDER: readonly ToolActivityStatus[] = [
  "running",
  "completed",
  "failed",
  "denied",
  "blocked",
  "cancelled",
];

export const TOOL_STATUS_PRESENTATION: Readonly<
  Record<ToolActivityStatus, ToolActivityStatusPresentation>
> = {
  running: { symbol: "◌", label: "running", tone: "tool" },
  completed: { symbol: "✓", label: "completed", tone: "success" },
  failed: { symbol: "✗", label: "failed", tone: "error" },
  denied: { symbol: "⊘", label: "denied", tone: "warning" },
  blocked: { symbol: "■", label: "blocked", tone: "warning" },
  cancelled: { symbol: "–", label: "cancelled", tone: "muted" },
};

export function toolStatusPresentation(
  status: ToolActivityStatus,
): ToolActivityStatusPresentation {
  return TOOL_STATUS_PRESENTATION[status] ?? TOOL_STATUS_PRESENTATION.failed;
}

export function toneColor(tokens: ThemeTokens, tone: ToolActivityTone): string {
  return tokens[tone];
}

export function summarizeToolActivities(
  activities: readonly ToolActivity[],
  compact = false,
): string {
  if (activities.length === 0) return "No tool activity yet";
  if (compact) {
    return `${activities.length} ${activities.length === 1 ? "call" : "calls"}`;
  }
  const counts = new Map<ToolActivityStatus, number>();
  for (const activity of activities) {
    counts.set(activity.status, (counts.get(activity.status) ?? 0) + 1);
  }
  const parts: string[] = [];
  for (const status of STATUS_ORDER) {
    const count = counts.get(status);
    if (count !== undefined && count > 0) {
      parts.push(`${count} ${TOOL_STATUS_PRESENTATION[status].label}`);
    }
  }
  const calls = activities.length === 1 ? "call" : "calls";
  return `${activities.length} ${calls} · ${parts.join(" · ")}`;
}

export function toolActivityItemId(id: string): string {
  return `tool-activity-item-${id}`;
}

export type ToolActivityItemViewProps = {
  activity: ToolActivity;
  tokens: ThemeTokens;
  compact?: boolean;
};

export function ToolActivityItemView({
  activity,
  tokens,
  compact = false,
}: ToolActivityItemViewProps) {
  const presentation = toolStatusPresentation(activity.status);
  const color = toneColor(tokens, presentation.tone);
  const name = truncateDisplayText(activity.name, compact ? 18 : 28);
  const target =
    activity.target === undefined
      ? null
      : truncateDisplayText(activity.target, compact ? 18 : 40);
  const summary = truncateDisplayText(
    activity.summary,
    compact ? 60 : 120,
  );
  const duration = formatDuration(activity.durationMs);

  return (
    <box
      id={toolActivityItemId(activity.id)}
      flexDirection="column"
      width="100%"
      flexShrink={0}
    >
      <text wrapMode="none" truncate width="100%">
        <span fg={color}>
          {presentation.symbol} {presentation.label}
        </span>
        <span fg={tokens.text}> {name}</span>
        {target !== null ? <span fg={tokens.muted}> · {target}</span> : null}
        {duration !== null ? (
          <span fg={tokens.secondary}> · {duration}</span>
        ) : null}
      </text>
      <text fg={tokens.secondary} wrapMode="none" truncate width="100%">
        {"  "}
        {summary.length > 0 ? summary : "(no summary)"}
      </text>
    </box>
  );
}

export type ToolActivityPanelViewProps = {
  activities: readonly ToolActivity[];
  tokens: ThemeTokens;
  layout: ResponsiveLayout;
  expanded?: boolean;
  onToggle?: () => void;
};

export function ToolActivityPanelView({
  activities,
  tokens,
  layout,
  expanded = false,
  onToggle,
}: ToolActivityPanelViewProps) {
  const marker = expanded ? "▾" : "▸";
  const summary = summarizeToolActivities(activities, layout.compact);
  const listHeight =
    activities.length === 0
      ? 0
      : Math.min(activities.length * 2, layout.compact ? 4 : 8);

  return (
    <box
      id={TOOL_ACTIVITY_PANEL_ID}
      flexDirection="column"
      width="100%"
      flexShrink={0}
      backgroundColor={tokens.panel}
      border={layout.compact ? undefined : ["top"]}
      borderStyle="single"
      borderColor={tokens.panelBorder}
      paddingLeft={1}
      paddingRight={1}
    >
      <box
        id={TOOL_ACTIVITY_HEADER_ID}
        flexDirection="row"
        justifyContent="space-between"
        width="100%"
        flexShrink={0}
        onMouseDown={onToggle}
      >
        <text
          id="tool-activity-summary"
          wrapMode="none"
          truncate
          flexShrink={1}
        >
          <span fg={tokens.tool}>{marker}</span>
          <span fg={tokens.secondary}> Tool activity </span>
          <span fg={tokens.muted}>· {summary}</span>
        </text>
        <text
          id="tool-activity-toggle-label"
          fg={tokens.muted}
          wrapMode="none"
          flexShrink={0}
          marginLeft={1}
        >
          {expanded ? "collapse" : "expand"}
        </text>
      </box>
      {expanded ? (
        activities.length === 0 ? (
          <text
            id={TOOL_ACTIVITY_EMPTY_ID}
            fg={tokens.muted}
            wrapMode="word"
          >
            No tool activity recorded yet.
          </text>
        ) : (
          <scrollbox
            id={TOOL_ACTIVITY_LIST_ID}
            width="100%"
            height={listHeight}
            scrollY
            scrollX={false}
            flexShrink={0}
          >
            {activities.map((activity) => (
              <ToolActivityItemView
                key={activity.id}
                activity={activity}
                tokens={tokens}
                compact={layout.compact}
              />
            ))}
          </scrollbox>
        )
      ) : null}
    </box>
  );
}

export type ToolActivityPanelProps = {
  state: Pick<AppState, "toolActivities">;
  /** Controlled expanded state (e.g. TASK-024 /activity toggle). */
  expanded?: boolean;
  /** Initial state for uncontrolled usage. */
  defaultExpanded?: boolean;
  onToggle?: (expanded: boolean) => void;
};

export function ToolActivityPanel({
  state,
  expanded: controlledExpanded,
  defaultExpanded = false,
  onToggle,
}: ToolActivityPanelProps) {
  const { tokens } = useTheme();
  const dimensions = useTerminalDimensions();
  const layout = useMemo(
    () => resolveResponsiveLayout(dimensions.width, dimensions.height),
    [dimensions.width, dimensions.height],
  );
  const [localExpanded, setLocalExpanded] = useState(defaultExpanded);
  const expanded = controlledExpanded ?? localExpanded;

  const handleToggle = useCallback(() => {
    const next = !expanded;
    if (controlledExpanded === undefined) setLocalExpanded(next);
    onToggle?.(next);
  }, [controlledExpanded, expanded, onToggle]);

  return (
    <ToolActivityPanelView
      activities={state.toolActivities}
      tokens={tokens}
      layout={layout}
      expanded={expanded}
      onToggle={handleToggle}
    />
  );
}

export function ToolActivity({ state }: { state: AppState }) {
  return <ToolActivityPanel state={state} />;
}
