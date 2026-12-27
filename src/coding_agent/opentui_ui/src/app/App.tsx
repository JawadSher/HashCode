import { useState } from "react";
import { useKeyboard } from "@opentui/react";
import { Composer } from "../components/Composer";
import { Conversation } from "../components/Conversation";
import { ErrorBanner } from "../components/Errors";
import { LoadingIndicator } from "../components/Loading";
import { StatusBar } from "../components/StatusBar";
import { ToolActivityPanel } from "../components/ToolActivity";
import { ApprovalPanel } from "../components/Approval";
import { CommandFeedback, CommandPalette } from "../components/Commands";
import { SessionManager } from "../components/Session";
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
  onOpenSessionManager?: () => void;
  /** Invoke a slash command through the backend. */
  onCommand?: (name: string, argument?: string) => void;
  /** Session operations through backend callbacks. */
  onListSessions?: () => void;
  onNewSession?: () => void;
  onResumeSession?: (sessionId: string) => void;
  onDeleteSession?: (sessionId: string) => void;
  sessionManagerOpen?: boolean;
  onSessionManagerClose?: () => void;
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
  onOpenSessionManager,
  onCommand = noop,
  onListSessions,
  onNewSession = noop,
  onResumeSession = noop,
  onDeleteSession = noop,
  sessionManagerOpen = false,
  onSessionManagerClose,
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
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);
  const visibleError =
    latestError !== null && latestError.id !== dismissedErrorId
      ? latestError
      : null;

  useKeyboard((event) => {
    if (event.name === "s" && event.ctrl) {
      event.preventDefault();
      onOpenSessionManager?.();
    }
  });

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
        commandSurface={
          commandPaletteOpen ? (
            <CommandPalette
              onInvoke={(name, argument) => {
                onCommand(name, argument);
                setCommandPaletteOpen(false);
              }}
              onClose={() => setCommandPaletteOpen(false)}
            />
          ) : sessionManagerOpen ? (
            <SessionManager
              sessions={state.sessions}
              activeSessionId={state.sessionId}
              loading={state.sessionsLoading}
              error={state.sessionsError}
              onNew={onNewSession}
              onResume={onResumeSession}
              onDelete={onDeleteSession}
              onRefresh={onListSessions}
              onClose={onSessionManagerClose}
            />
          ) : state.commandResults.length > 0 ? (
            <CommandFeedback results={state.commandResults} />
          ) : undefined
        }
        conversation={
          <Conversation
            state={state}
            active={
              pendingApproval === null &&
              !commandPaletteOpen &&
              !sessionManagerOpen
            }
          />
        }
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
              onCommandPalette={() => {
                onCommandPalette?.();
                setCommandPaletteOpen(true);
              }}
              busy={busy}
              disabled={composerDisabled}
            />
          ) : undefined
        }
      />
    </ThemeProvider>
  );
}
