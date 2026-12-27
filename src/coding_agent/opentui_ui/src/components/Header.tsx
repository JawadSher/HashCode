import { useTerminalDimensions } from "@opentui/react";
import { resolveResponsiveLayout, type ResponsiveLayout } from "../app/layout";
import type { AppState } from "../state";
import { useTheme } from "../themes";
import type { ThemeTokens } from "../themes/tokens";

const MAX_SESSION_DISPLAY = 12;

export function formatHeaderMetadata(state: AppState): string {
  const model = state.model || "Model loading";
  const provider = state.provider || "Provider loading";
  const mode = state.mode || "build";
  return `${model} · ${provider} · ${mode}`;
}

export function formatSessionMetadata(state: AppState): string {
  if (!state.sessionId) return "session loading";
  const id =
    state.sessionId.length > MAX_SESSION_DISPLAY
      ? `${state.sessionId.slice(0, MAX_SESSION_DISPLAY - 1)}…`
      : state.sessionId;
  return `session ${id}`;
}

export type HeaderViewProps = {
  state: AppState;
  tokens: ThemeTokens;
  layout: ResponsiveLayout;
};

export function HeaderView({ state, tokens, layout }: HeaderViewProps) {
  return (
    <box
      id="app-header"
      flexDirection="row"
      justifyContent="space-between"
      alignItems="center"
      width="100%"
      flexShrink={0}
      paddingTop={layout.headerPaddingTop}
      paddingBottom={layout.showHeaderMetadata ? 1 : 0}
      border={layout.showHeaderMetadata ? ["bottom"] : undefined}
      borderStyle="single"
      borderColor={tokens.border}
    >
      <text
        fg={tokens.text}
        wrapMode="none"
        truncate
        flexShrink={0}
      >
        <strong>HashCode</strong>
        {layout.showHeaderSubtitle ? (
          <span fg={tokens.muted}> / coding agent</span>
        ) : null}
      </text>
      {layout.showHeaderMetadata ? (
        <text
          fg={tokens.secondary}
          wrapMode="none"
          truncate
          flexShrink={1}
          marginLeft={1}
        >
          {formatHeaderMetadata(state)}
          {layout.showHeaderSession ? (
            <span fg={tokens.muted}>
              {" · "}
              {formatSessionMetadata(state)}
            </span>
          ) : null}
        </text>
      ) : null}
    </box>
  );
}

export function Header({ state }: { state: AppState }) {
  const { tokens } = useTheme();
  const dimensions = useTerminalDimensions();
  const layout = resolveResponsiveLayout(dimensions.width, dimensions.height);
  return <HeaderView state={state} tokens={tokens} layout={layout} />;
}
