import { useState } from "react";
import { Composer } from "../components/Composer";
import { Conversation } from "../components/Conversation";
import { ErrorBanner } from "../components/Errors";
import { LoadingIndicator } from "../components/Loading";
import { StatusBar } from "../components/StatusBar";
import { ToolActivityPanel } from "../components/ToolActivity";
import {
  initialState,
  isAgentBusyStatus,
  selectLatestError,
  type AppState,
} from "../state";
import { ThemeProvider } from "../themes";
import { AppShell } from "./AppShell";

const noop = () => {};

export type AppProps = {
  /** App state is owned by the wiring layer (TASK-026) or supplied by tests. */
  state?: AppState;
  /** Callback for composer submission; wired to the backend in TASK-026. */
  onSubmit?: (text: string) => void;
  /** Callback for Esc/cancel in the composer; wired to the backend in TASK-026. */
  onCancel?: () => void;
  /** Placeholder hook for the TASK-024 command palette surface. */
  onCommandPalette?: () => void;
  /** Override derived agent-busy state for the composer. */
  composerBusy?: boolean;
  /** Disable composer submission while the backend is not connected. */
  composerDisabled?: boolean;
};

export function App({
  state = initialState,
  onSubmit = noop,
  onCancel,
  onCommandPalette,
  composerBusy,
  composerDisabled = false,
}: AppProps) {
  const busy = composerBusy ?? isAgentBusyStatus(state.status);
  const latestError = selectLatestError(state);
  const [dismissedErrorId, setDismissedErrorId] = useState<string | null>(null);
  const visibleError =
    latestError !== null && latestError.id !== dismissedErrorId
      ? latestError
      : null;

  return (
    <ThemeProvider theme={state.theme} availableThemes={state.availableThemes}>
      <AppShell
        state={state}
        error={
          visibleError !== null ? (
            <ErrorBanner
              error={visibleError}
              onDismiss={() => setDismissedErrorId(visibleError.id)}
            />
          ) : undefined
        }
        conversation={<Conversation state={state} />}
        activity={
          state.toolActivities.length > 0 ? (
            <ToolActivityPanel state={state} />
          ) : undefined
        }
        loading={<LoadingIndicator state={state} />}
        statusBar={<StatusBar state={state} />}
        composer={
          <Composer
            onSubmit={onSubmit}
            onCancel={onCancel}
            onCommandPalette={onCommandPalette}
            busy={busy}
            disabled={composerDisabled}
          />
        }
      />
    </ThemeProvider>
  );
}
