import type { ReactNode } from "react";
import { useTerminalDimensions } from "@opentui/react";
import { HeaderView } from "../components/Header";
import { WelcomeView } from "../components/Welcome";
import type { AppState } from "../state";
import { useTheme } from "../themes";
import type { ThemeTokens } from "../themes/tokens";
import { resolveResponsiveLayout, type ResponsiveLayout } from "./layout";

export type AppShellProps = {
  state: AppState;
  /** Error banner region shown above primary content (TASK-022). */
  error?: ReactNode;
  /** Correlated approval region shown above interaction chrome (TASK-023). */
  approval?: ReactNode;
  /** Command/session surfaces (TASK-024). */
  commandSurface?: ReactNode;
  /** Primary content region (TASK-020 conversation or welcome state). */
  conversation?: ReactNode;
  /** Tool activity panel region above the composer (TASK-022). */
  activity?: ReactNode;
  /** Loading indicator region above the composer (TASK-022). */
  loading?: ReactNode;
  /** Composer region (TASK-021). */
  composer?: ReactNode;
  /** Status bar region (TASK-022). */
  statusBar?: ReactNode;
};

export type AppShellViewProps = AppShellProps & {
  tokens: ThemeTokens;
  layout: ResponsiveLayout;
};

export function AppShellView({
  state,
  error,
  approval,
  commandSurface,
  conversation,
  activity,
  loading,
  composer,
  statusBar,
  tokens,
  layout,
}: AppShellViewProps) {
  return (
    <box
      id="app-shell"
      flexDirection="column"
      width="100%"
      height="100%"
      backgroundColor={tokens.background}
      paddingLeft={layout.horizontalPadding}
      paddingRight={layout.horizontalPadding}
      overflow="hidden"
      minHeight={layout.shellRegionsMinHeight}
    >
      <HeaderView state={state} tokens={tokens} layout={layout} />
      {error ? (
        <box id="error-region" flexDirection="column" flexShrink={0} width="100%">
          {error}
        </box>
      ) : null}
      {approval ? (
        <box id="approval-region" flexDirection="column" flexShrink={0} width="100%">
          {approval}
        </box>
      ) : null}
      {commandSurface ? (
        <box id="command-region" flexDirection="column" flexShrink={0} width="100%">
          {commandSurface}
        </box>
      ) : null}
      <box
        id="content-region"
        flexDirection="column"
        flexGrow={1}
        flexShrink={1}
        overflow="hidden"
        minHeight={0}
      >
        {conversation ?? (
          <WelcomeView state={state} tokens={tokens} layout={layout} />
        )}
      </box>
      {activity ? (
        <box
          id="activity-region"
          flexDirection="column"
          flexShrink={0}
          marginTop={layout.compact ? 0 : 1}
        >
          {activity}
        </box>
      ) : null}
      {loading ? (
        <box
          id="loading-region"
          flexDirection="column"
          flexShrink={0}
          marginTop={layout.compact ? 0 : 1}
        >
          {loading}
        </box>
      ) : null}
      {composer ? (
        <box
          id="composer-region"
          flexDirection="column"
          flexShrink={0}
          marginTop={layout.compact ? 0 : 1}
        >
          {composer}
        </box>
      ) : null}
      {statusBar ? (
        <box
          id="status-region"
          flexDirection="row"
          justifyContent="space-between"
          flexShrink={0}
          marginTop={layout.compact ? 0 : 1}
        >
          {statusBar}
        </box>
      ) : null}
    </box>
  );
}

export function AppShell({
  state,
  error,
  approval,
  commandSurface,
  conversation,
  activity,
  loading,
  composer,
  statusBar,
}: AppShellProps) {
  const { tokens } = useTheme();
  const dimensions = useTerminalDimensions();
  const layout = resolveResponsiveLayout(dimensions.width, dimensions.height);
  return (
    <AppShellView
      state={state}
      error={error}
      approval={approval}
      commandSurface={commandSurface}
      conversation={conversation}
      activity={activity}
      loading={loading}
      composer={composer}
      statusBar={statusBar}
      tokens={tokens}
      layout={layout}
    />
  );
}
