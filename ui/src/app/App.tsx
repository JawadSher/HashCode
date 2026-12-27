import { useState } from "react";
import { Composer } from "../components/Composer";
import { Conversation } from "../components/Conversation";
import { ErrorBanner } from "../components/Errors";
import { LoadingIndicator } from "../components/Loading";
import { StatusBar } from "../components/StatusBar";
import { ToolActivityPanel } from "../components/ToolActivity";
import { ApprovalPanel } from "../components/Approval";
import type { ApprovalChoice } from "../protocol";
import {
  initialState,
  isAgentBusyStatus,
  selectLatestError,
  selectPendingApproval,
  selectResolvedApproval,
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
  /** Correlated approval response callback; wired to the backend in TASK-026. */
  onApprovalResponse?: (
    id: string,
    choice: ApprovalChoice,
    confirmation?: string,
  ) => void;
};

export function App({
  state = initialState,
  onSubmit = noop,
  onCancel,
  onCommandPalette,
  composerBusy,
  composerDisabled = false,
  onApprovalResponse = noop,
}: AppProps) {
  const busy = composerBusy ?? isAgentBusyStatus(state.status);
  const latestError = selectLatestError(state);
  const pendingApproval = selectPendingApproval(state.approvalRequests);
  const resolvedApproval = selectResolvedApproval(state.approvalRequests);
  const visibleApproval = pendingApproval ?? resolvedApproval;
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
        approval={
          visibleApproval !== null ? (
            <ApprovalPanel
              request={visibleApproval}
              onRespond={onApprovalResponse}
              active={pendingApproval !== null}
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
          pendingApproval === null ? (
            <Composer
              onSubmit={onSubmit}
              onCancel={onCancel}
              onCommandPalette={onCommandPalette}
              busy={busy}
              disabled={composerDisabled}
            />
          ) : undefined
        }
      />
    </ThemeProvider>
  );
}
