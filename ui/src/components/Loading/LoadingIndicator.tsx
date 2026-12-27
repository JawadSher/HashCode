import { useMemo } from "react";
import { useTerminalDimensions } from "@opentui/react";
import { resolveResponsiveLayout, type ResponsiveLayout } from "../../app/layout";
import type { AppState } from "../../state";
import { useTheme } from "../../themes";
import type { ThemeTokens } from "../../themes/tokens";

export const LOADING_INDICATOR_ID = "loading-indicator";
export const LOADING_LABEL_ID = "loading-label";

export type LoadingKind =
  | "connecting"
  | "thinking"
  | "streaming"
  | "tool"
  | "approval";

export type LoadingPresentation = {
  symbol: string;
  label: string;
  tone: "info" | "accent" | "tool" | "approval";
};

export const LOADING_PRESENTATION: Readonly<
  Record<LoadingKind, LoadingPresentation>
> = {
  connecting: {
    symbol: "◌",
    label: "Connecting to backend…",
    tone: "info",
  },
  thinking: { symbol: "…", label: "Thinking…", tone: "accent" },
  streaming: { symbol: "›", label: "Streaming response…", tone: "accent" },
  tool: { symbol: "⚙", label: "Running tool…", tone: "tool" },
  approval: { symbol: "!", label: "Waiting for approval…", tone: "approval" },
};

/**
 * Derive the loading indicator purely from AppState. Labels are fixed status
 * descriptions; state.detail is intentionally not displayed to avoid exposing
 * private model reasoning.
 */
export function selectLoadingKind(state: AppState): LoadingKind | null {
  if (state.connection === "connecting") return "connecting";
  if (state.connection !== "connected") return null;
  switch (state.status) {
    case "thinking":
      return "thinking";
    case "responding":
      return "streaming";
    case "tool":
      return "tool";
    case "approval":
      return "approval";
    default:
      return null;
  }
}

export type LoadingIndicatorViewProps = {
  kind: LoadingKind | null;
  tokens: ThemeTokens;
  layout: ResponsiveLayout;
};

export function LoadingIndicatorView({
  kind,
  tokens,
  layout,
}: LoadingIndicatorViewProps) {
  if (kind === null) return null;
  const presentation = LOADING_PRESENTATION[kind];
  const color = tokens[presentation.tone];

  return (
    <box
      id={LOADING_INDICATOR_ID}
      width="100%"
      flexShrink={0}
      flexDirection="row"
      paddingLeft={1}
      paddingRight={1}
    >
      <text
        id={LOADING_LABEL_ID}
        fg={color}
        wrapMode="none"
        truncate
        width="100%"
      >
        {presentation.symbol} {presentation.label}
      </text>
    </box>
  );
}

export function LoadingIndicator({ state }: { state: AppState }) {
  const { tokens } = useTheme();
  const dimensions = useTerminalDimensions();
  const layout = useMemo(
    () => resolveResponsiveLayout(dimensions.width, dimensions.height),
    [dimensions.width, dimensions.height],
  );
  const kind = selectLoadingKind(state);
  if (kind === null) return null;
  return (
    <LoadingIndicatorView kind={kind} tokens={tokens} layout={layout} />
  );
}
