import React, { useState } from "react";
import { createCliRenderer } from "@opentui/core";
import { createRoot, useTerminalDimensions } from "@opentui/react";
import { initialState, type AppState, type Message } from "./state";
import { ThemeProvider, useTheme } from "./themes";

function roleColor(message: Message, tokens: ReturnType<typeof useTheme>["tokens"]): string {
  switch (message.role) {
    case "user":
      return tokens.user;
    case "assistant":
      return tokens.assistant;
    case "tool":
      return tokens.tool;
    case "error":
      return tokens.error;
  }
}

function AppContent({ state }: { state: AppState }) {
  const { tokens } = useTheme();
  const [draft] = useState("");
  const dimensions = useTerminalDimensions();
  const compact = dimensions.height < 18 || dimensions.width < 56;
  return (
    <box
      flexDirection="column"
      width="100%"
      height="100%"
      backgroundColor={tokens.background}
      paddingLeft={2}
      paddingRight={2}
    >
      <box
        flexDirection="row"
        justifyContent="space-between"
        paddingTop={compact ? 0 : 1}
        paddingBottom={1}
      >
        <text fg={tokens.text}>
          <strong>HashCode</strong> <span fg={tokens.muted}>/ coding agent</span>
        </text>
        {!compact && (
          <text fg={tokens.secondary}>
            {state.model || "Model loading"} · {state.provider || "Provider loading"}
          </text>
        )}
      </box>
      <box flexDirection="column" flexGrow={1}>
        {state.messages.length === 0 ? (
          <box flexDirection="column" justifyContent="center" flexGrow={1}>
            <text fg={tokens.accent}>
              <strong>HashCode</strong>
            </text>
            <text fg={tokens.text}>What would you like to work on?</text>
            <text fg={tokens.secondary}>
              {state.cwd || "Loading project directory…"}
            </text>
            {!compact && (
              <text fg={tokens.muted}>
                Ask about your project, request a change, or use /help for commands.
              </text>
            )}
          </box>
        ) : (
          <scrollbox flexGrow={1} stickyScroll={true}>
            {state.messages.map((message) => (
              <box key={message.id} flexDirection="column" paddingTop={1}>
                <text fg={roleColor(message, tokens)}>
                  {message.role.toUpperCase()}
                </text>
                <text fg={tokens.text} wrapMode="word">
                  {message.text}
                </text>
              </box>
            ))}
          </scrollbox>
        )}
      </box>
      <box
        flexDirection="column"
        borderStyle="single"
        borderColor={tokens.border}
        backgroundColor={tokens.panel}
        paddingLeft={1}
        paddingRight={1}
        paddingTop={1}
        paddingBottom={1}
      >
        <textarea
          initialValue={draft}
          placeholder="Ask anything…"
          minHeight={2}
          maxHeight={5}
          wrapMode="word"
          focused
        />
        <box
          flexDirection="row"
          justifyContent="space-between"
          paddingTop={1}
        >
          <text fg={tokens.secondary}>
            {state.mode} · {state.model || "model"}
          </text>
          {!compact && (
            <text fg={tokens.muted}>
              Enter send  ·  Shift+Enter newline  ·  Esc cancel
            </text>
          )}
        </box>
      </box>
      <box flexDirection="row" justifyContent="space-between" paddingTop={1}>
        <text fg={tokens.secondary}>
          {state.status}: {state.detail}
        </text>
        {!compact && (
          <text fg={tokens.muted}>Ctrl+P commands · /help</text>
        )}
      </box>
    </box>
  );
}

export function App() {
  const [state] = useState<AppState>(initialState);
  return (
    <ThemeProvider theme={state.theme} availableThemes={state.availableThemes}>
      <AppContent state={state} />
    </ThemeProvider>
  );
}

const renderer = await createCliRenderer({ exitOnCtrlC: true });
createRoot(renderer).render(<App />);
