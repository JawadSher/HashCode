import { useTerminalDimensions } from "@opentui/react";
import { resolveResponsiveLayout, type ResponsiveLayout } from "../app/layout";
import type { AppState } from "../state";
import { useTheme } from "../themes";
import type { ThemeTokens } from "../themes/tokens";

export const WELCOME_PROMPT = "What would you like to work on?";
export const WELCOME_HINT =
  "Ask about your project, request a change, or use /help for commands.";

export type WelcomeViewProps = {
  state: AppState;
  tokens: ThemeTokens;
  layout: ResponsiveLayout;
};

export function WelcomeView({ state, tokens, layout }: WelcomeViewProps) {
  return (
    <box
      id="welcome"
      flexDirection="column"
      justifyContent="center"
      alignItems="flex-start"
      flexGrow={1}
      paddingTop={layout.compact ? 0 : 1}
      paddingBottom={layout.compact ? 0 : 1}
    >
      <text fg={tokens.accent}>
        <strong>HashCode</strong>
      </text>
      <text
        fg={tokens.text}
        marginTop={layout.compact ? 0 : 1}
        wrapMode="word"
      >
        {WELCOME_PROMPT}
      </text>
      {layout.showWelcomeContext ? (
        <text
          fg={tokens.secondary}
          marginTop={1}
          wrapMode="word"
        >
          <span fg={tokens.muted}>Project  </span>
          {state.cwd || "Loading project directory…"}
          <span fg={tokens.muted}>
            {"  ·  "}
            {state.mode || "build"} mode
          </span>
        </text>
      ) : null}
      {layout.showWelcomeHints ? (
        <text
          fg={tokens.muted}
          marginTop={1}
          wrapMode="word"
        >
          {WELCOME_HINT}
        </text>
      ) : null}
    </box>
  );
}

export function Welcome({ state }: { state: AppState }) {
  const { tokens } = useTheme();
  const dimensions = useTerminalDimensions();
  const layout = resolveResponsiveLayout(dimensions.width, dimensions.height);
  return <WelcomeView state={state} tokens={tokens} layout={layout} />;
}
