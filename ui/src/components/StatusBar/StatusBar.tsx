import { useMemo } from "react";
import { useTerminalDimensions } from "@opentui/react";
import { resolveResponsiveLayout, type ResponsiveLayout } from "../../app/layout";
import type { AppState, ConnectionStatus } from "../../state";
import { useTheme } from "../../themes";
import type { ThemeTokens } from "../../themes/tokens";
import { truncateDisplayText } from "../../utils/display";

export const STATUS_BAR_ID = "status-bar";
export const STATUS_BAR_MAIN_ID = "status-bar-main";
export const STATUS_BAR_DETAIL_ID = "status-bar-detail";

export type StatusTone =
  | "text"
  | "muted"
  | "secondary"
  | "accent"
  | "info"
  | "success"
  | "warning"
  | "error"
  | "tool"
  | "approval";

export type StatusPresentation = {
  symbol: string;
  label: string;
  tone: StatusTone;
};

export const CONNECTION_PRESENTATION: Readonly<
  Record<ConnectionStatus, StatusPresentation>
> = {
  connecting: { symbol: "◌", label: "connecting", tone: "info" },
  connected: { symbol: "●", label: "connected", tone: "success" },
  disconnected: { symbol: "○", label: "disconnected", tone: "muted" },
  error: { symbol: "✗", label: "error", tone: "error" },
};

export function connectionPresentation(
  connection: ConnectionStatus,
): StatusPresentation {
  return CONNECTION_PRESENTATION[connection] ?? CONNECTION_PRESENTATION.error;
}

export function turnPresentation(status: string): StatusPresentation {
  switch (status) {
    case "idle":
      return { symbol: "■", label: "idle", tone: "secondary" };
    case "thinking":
      return { symbol: "…", label: "thinking", tone: "info" };
    case "responding":
      return { symbol: "›", label: "responding", tone: "accent" };
    case "tool":
      return { symbol: "⚙", label: "tool", tone: "tool" };
    case "approval":
      return { symbol: "!", label: "approval", tone: "approval" };
    case "error":
      return { symbol: "✗", label: "error", tone: "error" };
    case "cancelled":
      return { symbol: "–", label: "cancelled", tone: "muted" };
    default: {
      const label =
        truncateDisplayText(status, 16) || "unknown";
      return { symbol: "·", label, tone: "muted" };
    }
  }
}

export function statusToneColor(tokens: ThemeTokens, tone: StatusTone): string {
  return tokens[tone];
}

export function truncateSessionId(sessionId: string, maxLength = 12): string {
  const normalized = truncateDisplayText(sessionId, Math.max(1, maxLength));
  if (normalized.length === 0) return "session loading";
  return normalized;
}

export type StatusBarModel = {
  connection: StatusPresentation;
  turn: StatusPresentation;
  mode: string;
  model: string;
  provider: string;
  session: string;
  detail: string;
};

export function buildStatusBarModel(
  state: AppState,
  layout: ResponsiveLayout,
): StatusBarModel {
  const compact = layout.compact;
  return {
    connection: connectionPresentation(state.connection),
    turn: turnPresentation(state.status),
    mode:
      truncateDisplayText(state.mode || "build", compact ? 12 : 16) || "build",
    model: truncateDisplayText(
      state.model || "model loading",
      compact ? 14 : 24,
    ),
    provider: truncateDisplayText(
      state.provider || "provider loading",
      compact ? 12 : 20,
    ),
    session: truncateSessionId(state.sessionId, compact ? 8 : 12),
    detail: truncateDisplayText(
      state.detail || "Ready",
      compact ? 48 : 80,
    ),
  };
}

export type StatusBarViewProps = {
  state: AppState;
  tokens: ThemeTokens;
  layout: ResponsiveLayout;
};

export function StatusBarView({ state, tokens, layout }: StatusBarViewProps) {
  const model = buildStatusBarModel(state, layout);
  const connectionColor = statusToneColor(tokens, model.connection.tone);
  const turnColor = statusToneColor(tokens, model.turn.tone);

  return (
    <box
      id={STATUS_BAR_ID}
      flexDirection="column"
      width="100%"
      flexShrink={0}
      border={["top"]}
      borderStyle="single"
      borderColor={tokens.border}
    >
      <box
        id={STATUS_BAR_MAIN_ID}
        flexDirection="row"
        justifyContent="space-between"
        width="100%"
        flexShrink={0}
      >
        <text
          id="status-bar-state"
          wrapMode="none"
          truncate
          flexShrink={1}
        >
          <span fg={connectionColor}>
            {model.connection.symbol} {model.connection.label}
          </span>
          <span fg={tokens.muted}> · </span>
          <span fg={turnColor}>
            {model.turn.symbol} {model.turn.label}
          </span>
          <span fg={tokens.muted}> · </span>
          <span fg={tokens.secondary}>{model.mode}</span>
        </text>
        {!layout.compact ? (
          <text
            id="status-bar-metadata"
            wrapMode="none"
            truncate
            flexShrink={1}
            marginLeft={1}
          >
            <span fg={tokens.secondary}>
              {model.provider} / {model.model}
            </span>
            <span fg={tokens.muted}> · {model.session}</span>
          </text>
        ) : null}
      </box>
      <text
        id={STATUS_BAR_DETAIL_ID}
        fg={tokens.muted}
        wrapMode="none"
        truncate
        width="100%"
      >
        {model.detail}
      </text>
    </box>
  );
}

export function StatusBar({ state }: { state: AppState }) {
  const { tokens } = useTheme();
  const dimensions = useTerminalDimensions();
  const layout = useMemo(
    () => resolveResponsiveLayout(dimensions.width, dimensions.height),
    [dimensions.width, dimensions.height],
  );
  return <StatusBarView state={state} tokens={tokens} layout={layout} />;
}
