import { useMemo } from "react";
import { useTerminalDimensions } from "@opentui/react";
import { resolveResponsiveLayout, type ResponsiveLayout } from "../../app/layout";
import { selectLatestError, type AppError, type AppErrorSource, type AppState } from "../../state";
import { useTheme } from "../../themes";
import type { ThemeTokens } from "../../themes/tokens";
import { truncateDisplayText } from "../../utils/display";

export const ERROR_BANNER_ID = "error-banner";
export const ERROR_MESSAGE_ID = "error-message";
export const ERROR_DISMISS_ID = "error-dismiss";

export function errorSourceLabel(source: AppErrorSource): string {
  switch (source) {
    case "connection":
      return "Connection error";
    case "protocol":
      return "Protocol error";
    case "backend":
      return "Backend error";
    default:
      return "Error";
  }
}

export type ErrorBannerViewProps = {
  error: AppError | null | undefined;
  tokens: ThemeTokens;
  layout: ResponsiveLayout;
  onDismiss?: () => void;
};

export function ErrorBannerView({
  error,
  tokens,
  layout,
  onDismiss,
}: ErrorBannerViewProps) {
  if (!error) return null;
  const message = truncateDisplayText(
    error.message || "Unknown error",
    layout.compact ? 96 : 240,
  );
  const detail =
    error.detail === undefined || layout.compact
      ? null
      : truncateDisplayText(error.detail, 160);
  const code =
    error.code === undefined
      ? null
      : truncateDisplayText(error.code, 24);

  return (
    <box
      id={ERROR_BANNER_ID}
      width="100%"
      flexShrink={0}
      flexDirection="column"
      backgroundColor={tokens.panel}
      border={["left"]}
      borderStyle="single"
      borderColor={tokens.error}
      paddingLeft={1}
      paddingRight={1}
    >
      <box
        flexDirection="row"
        justifyContent="space-between"
        width="100%"
        flexShrink={0}
      >
        <text wrapMode="none" truncate flexShrink={1}>
          <span fg={tokens.error}>✗ {errorSourceLabel(error.source)}</span>
          {code !== null ? <span fg={tokens.muted}> [{code}]</span> : null}
        </text>
        {onDismiss ? (
          <text
            id={ERROR_DISMISS_ID}
            fg={tokens.muted}
            wrapMode="none"
            flexShrink={0}
            marginLeft={1}
            onMouseDown={onDismiss}
          >
            [dismiss]
          </text>
        ) : null}
      </box>
      <text
        id={ERROR_MESSAGE_ID}
        fg={tokens.text}
        wrapMode={layout.compact ? "none" : "word"}
        truncate={layout.compact}
        width="100%"
      >
        {message}
      </text>
      {detail !== null ? (
        <text
          id="error-detail"
          fg={tokens.muted}
          wrapMode="none"
          truncate
          width="100%"
        >
          {detail}
        </text>
      ) : null}
    </box>
  );
}

export type ErrorBannerProps = {
  state?: AppState;
  /** Explicit error override; otherwise the latest state error is displayed. */
  error?: AppError | null;
  onDismiss?: () => void;
};

export function ErrorBanner({ state, error, onDismiss }: ErrorBannerProps) {
  const { tokens } = useTheme();
  const dimensions = useTerminalDimensions();
  const layout = useMemo(
    () => resolveResponsiveLayout(dimensions.width, dimensions.height),
    [dimensions.width, dimensions.height],
  );
  const resolved = error !== undefined ? error : state ? selectLatestError(state) : null;
  return (
    <ErrorBannerView
      error={resolved}
      tokens={tokens}
      layout={layout}
      onDismiss={onDismiss}
    />
  );
}
