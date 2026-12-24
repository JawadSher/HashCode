import React, { useState } from "react";
import { createCliRenderer } from "@opentui/core";
import { createRoot, useTerminalDimensions } from "@opentui/react";
import { initialState, type AppState } from "./state";

const theme = { background: "#0A0A0A", text: "#E5E5E5", secondary: "#858585", muted: "#626262", accent: "#3B82F6", border: "#262626" };

function App() {
  const [state] = useState<AppState>(initialState);
  const [draft, setDraft] = useState("");
  const dimensions = useTerminalDimensions();
  const compact = dimensions.height < 18 || dimensions.width < 56;
  return (
    <box flexDirection="column" width="100%" height="100%" backgroundColor={theme.background} paddingLeft={2} paddingRight={2}>
      <box flexDirection="row" justifyContent="space-between" paddingTop={compact ? 0 : 1} paddingBottom={1}>
        <text fg={theme.text}><strong>HashCode</strong> <span fg={theme.muted}>/ coding agent</span></text>
        {!compact && <text fg={theme.secondary}>{state.model || "Model loading"} · {state.provider || "Provider loading"}</text>}
      </box>
      <box flexDirection="column" flexGrow={1}>
        {state.messages.length === 0 ? (
          <box flexDirection="column" justifyContent="center" flexGrow={1}>
            <text fg={theme.accent}><strong>HashCode</strong></text>
            <text fg={theme.text}>What would you like to work on?</text>
            <text fg={theme.secondary}>{state.cwd || "Loading project directory…"}</text>
            {!compact && <text fg={theme.muted}>Ask about your project, request a change, or use /help for commands.</text>}
          </box>
        ) : (
          <scrollbox flexGrow={1} stickyScroll={true}>
            {state.messages.map((message) => (
              <box key={message.id} flexDirection="column" paddingTop={1}>
                <text fg={message.role === "user" ? theme.accent : message.role === "error" ? "#D97777" : theme.secondary}>{message.role.toUpperCase()}</text>
                <text fg={theme.text} wrapMode="word">{message.text}</text>
              </box>
            ))}
          </scrollbox>
        )}
      </box>
      <box flexDirection="column" borderStyle="single" borderColor={theme.border} paddingLeft={1} paddingRight={1} paddingTop={1} paddingBottom={1}>
        <textarea initialValue={draft} placeholder="Ask anything…" minHeight={2} maxHeight={5} wrapMode="word" focused />
        <box flexDirection="row" justifyContent="space-between" paddingTop={1}>
          <text fg={theme.secondary}>{state.mode} · {state.model || "model"}</text>
          {!compact && <text fg={theme.muted}>Enter send  ·  Shift+Enter newline  ·  Esc cancel</text>}
        </box>
      </box>
      <box flexDirection="row" justifyContent="space-between" paddingTop={1}>
        <text fg={theme.secondary}>{state.status}: {state.detail}</text>
        {!compact && <text fg={theme.muted}>Ctrl+P commands · /help</text>}
      </box>
    </box>
  );
}

const renderer = await createCliRenderer({ exitOnCtrlC: true });
createRoot(renderer).render(<App />);
