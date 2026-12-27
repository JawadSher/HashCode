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
  /** Primary content region; TASK-020 will mount the conversation here. */
  conversation?: ReactNode;
  /** Reserved composer region; TASK-021 will mount the composer here. */
  composer?: ReactNode;
  /** Reserved status region; TASK-022 will mount the status bar here. */
  statusBar?: ReactNode;
};

export type AppShellViewProps = AppShellProps & {
  tokens: ThemeTokens;
  layout: ResponsiveLayout;
};

export function AppShellView({
  state,
  conversation,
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
    >
      <HeaderView state={state} tokens={tokens} layout={layout} />
      <box
        id="content-region"
        flexDirection="column"
        flexGrow={1}
        flexShrink={1}
        overflow="hidden"
      >
        {conversation ?? (
          <WelcomeView state={state} tokens={tokens} layout={layout} />
        )}
      </box>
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
  conversation,
  composer,
  statusBar,
}: AppShellProps) {
  const { tokens } = useTheme();
  const dimensions = useTerminalDimensions();
  const layout = resolveResponsiveLayout(dimensions.width, dimensions.height);
  return (
    <AppShellView
      state={state}
      conversation={conversation}
      composer={composer}
      statusBar={statusBar}
      tokens={tokens}
      layout={layout}
    />
  );
}
