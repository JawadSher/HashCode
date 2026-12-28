import type {
  ApprovalChoice,
  ApprovalResolutionStatus,
  BackendEvent,
  DeletionChallenge,
  SessionInfo,
  ToolOutcome,
} from "./protocol";
import {
  DEFAULT_THEME_NAME,
  THEME_NAMES,
  resolveAvailableThemes,
  resolveThemeName,
} from "./themes/registry";

const LINE_BREAK = String.fromCharCode(10);

export type MessageRole =
  | "user"
  | "assistant"
  | "tool"
  | "error"
  | "final_report";

export type Message = {
  id: string;
  role: MessageRole;
  text: string;
  streaming?: boolean;
  /** Optional final-report detail text. */
  details?: string;
  /** Optional final-report outcome; omitted for non-report messages. */
  success?: boolean;
};

export type ConnectionStatus =
  | "connecting"
  | "connected"
  | "disconnected"
  | "error";

export type ToolActivityStatus = "running" | ToolOutcome;

export type ToolActivity = {
  id: string;
  name: string;
  summary: string;
  target?: string;
  status: ToolActivityStatus;
  durationMs?: number;
};

export type AppErrorSource = "connection" | "protocol" | "backend";

export type AppError = {
  id: string;
  source: AppErrorSource;
  message: string;
  code?: string;
  detail?: string;
};

export const MAX_ERROR_HISTORY = 20;

/**
 * One pending or resolved approval request as reported by the backend.
 *
 * The frontend only represents backend state; every approval/permission
 * decision (including typed deletion validation) stays in Python.
 */
export type ApprovalRequestState = {
  id: string;
  prompt: string;
  choices: ApprovalChoice[];
  stage?: string;
  tool?: string;
  target?: string;
  reason?: string;
  /** Bounded preview text already sanitized by the backend. */
  preview?: string;
  /** Bounded unified diff text already sanitized by the backend. */
  diff?: string;
  deletionChallenge?: DeletionChallenge;
  /** Set once the backend reports `approval_resolved` for this request. */
  resolved?: {
    choice: ApprovalChoice;
    status: ApprovalResolutionStatus;
    message?: string;
  };
};

export type AppState = {
  messages: Message[];
  status: string;
  detail: string;
  connection: ConnectionStatus;
  toolActivities: ToolActivity[];
  errors: AppError[];
  approvalRequests: ApprovalRequestState[];
  sessions: SessionInfo[];
  sessionsLoading: boolean;
  sessionsError?: string;
  commandResults: CommandResult[];
  /** True once the backend reports an explicit `command_result.exit` signal. */
  exitRequested: boolean;
  sessionId: string;
  cwd: string;
  model: string;
  provider: string;
  mode: string;
  /** Canonical frontend theme name resolved from backend events. */
  theme: string;
  /** Known themes advertised by the backend, or all built-in themes initially. */
  availableThemes: string[];
  lastSequence: number;
};

export type CommandResult = {
  id: string;
  name: string;
  success: boolean;
  output?: string;
  error?: string;
  exit?: boolean;
  clear?: boolean;
};

const BUSY_AGENT_STATUSES: ReadonlySet<string> = new Set([
  "thinking",
  "responding",
  "tool",
  "approval",
]);

/** Whether the agent status should pause composer submission without losing drafts. */
export function isAgentBusyStatus(status: string): boolean {
  return BUSY_AGENT_STATUSES.has(status);
}

export const initialState: AppState = {
  messages: [],
  status: "idle",
  detail: "Ready",
  connection: "connecting",
  toolActivities: [],
  errors: [],
  approvalRequests: [],
  sessions: [],
  sessionsLoading: false,
  commandResults: [],
  exitRequested: false,
  sessionId: "",
  cwd: "",
  model: "",
  provider: "",
  mode: "build",
  theme: DEFAULT_THEME_NAME,
  availableThemes: [...THEME_NAMES],
  lastSequence: -1,
};

function toolActivityStatus(
  success: boolean,
  outcome: ToolOutcome | undefined,
): ToolActivityStatus {
  if (outcome !== undefined) return outcome;
  return success ? "completed" : "failed";
}

function upsertToolActivity(
  activities: ToolActivity[],
  id: string,
  update: (existing: ToolActivity | undefined) => ToolActivity,
): ToolActivity[] {
  const index = activities.findIndex((activity) => activity.id === id);
  if (index < 0) return [...activities, update(undefined)];
  return activities.map((activity, current) =>
    current === index ? update(activity) : activity,
  );
}

function appendError(state: AppState, error: AppError): AppError[] {
  return [...state.errors, error].slice(-MAX_ERROR_HISTORY);
}

/** Update the transport connection status (used by TASK-026 wiring/tests). */
export function setConnectionStatus(
  state: AppState,
  connection: ConnectionStatus,
): AppState {
  return state.connection === connection ? state : { ...state, connection };
}

export function setSessionsLoading(
  state: AppState,
  loading: boolean,
  error?: string,
): AppState {
  return {
    ...state,
    sessionsLoading: loading,
    ...(error === undefined ? { sessionsError: undefined } : { sessionsError: error }),
  };
}

/** Record a connection/protocol/backend error without discarding history. */
export function recordAppError(
  state: AppState,
  error: Omit<AppError, "id"> & { id?: string },
): AppState {
  const id =
    error.id ??
    `error:${error.source}:${state.lastSequence}:${state.errors.length}`;
  const next: AppError = {
    id,
    source: error.source,
    message: error.message,
    ...(error.code !== undefined ? { code: error.code } : {}),
    ...(error.detail !== undefined ? { detail: error.detail } : {}),
  };
  return {
    ...state,
    connection: error.source === "connection" ? "error" : state.connection,
    errors: appendError(state, next),
  };
}

/** Dismiss a specific error, or the latest error when no id is supplied. */
export function dismissAppError(state: AppState, id?: string): AppState {
  if (state.errors.length === 0) return state;
  const targetId = id ?? state.errors[state.errors.length - 1].id;
  const errors = state.errors.filter((error) => error.id !== targetId);
  return errors.length === state.errors.length ? state : { ...state, errors };
}

export function selectLatestError(state: AppState): AppError | null {
  return state.errors.length > 0
    ? state.errors[state.errors.length - 1]
    : null;
}

export function selectRunningToolActivities(
  activities: readonly ToolActivity[],
): ToolActivity[] {
  return activities.filter((activity) => activity.status === "running");
}

function upsertApprovalRequest(
  requests: ApprovalRequestState[],
  id: string,
  update: (existing: ApprovalRequestState | undefined) => ApprovalRequestState,
): ApprovalRequestState[] {
  const index = requests.findIndex((request) => request.id === id);
  if (index < 0) return [...requests, update(undefined)];
  return requests.map((request, current) =>
    current === index ? update(request) : request,
  );
}

/** The first still-pending approval, if any (approval display order). */
export function selectPendingApproval(
  requests: readonly ApprovalRequestState[],
): ApprovalRequestState | null {
  return requests.find((request) => request.resolved === undefined) ?? null;
}

export function selectResolvedApproval(
  requests: readonly ApprovalRequestState[],
): ApprovalRequestState | null {
  for (let index = requests.length - 1; index >= 0; index -= 1) {
    if (requests[index].resolved !== undefined) return requests[index];
  }
  return null;
}

export function applyEvent(
  state: AppState,
  sequence: number,
  event: BackendEvent,
): AppState {
  if (!Number.isSafeInteger(sequence) || sequence <= state.lastSequence) {
    return state;
  }
  const next = { ...state, lastSequence: sequence };
  const appendOnce = (message: Message) => {
    const index = next.messages.findIndex((item) => item.id === message.id);
    if (index < 0) next.messages = [...next.messages, message];
    else {
      next.messages = next.messages.map((item, i) =>
        i === index ? { ...item, ...message } : item,
      );
    }
  };

  switch (event.type) {
    case "hello": {
      const theme =
        event.theme === undefined
          ? next.theme
          : resolveThemeName(event.theme);
      const availableThemes =
        event.themes === undefined
          ? next.availableThemes
          : resolveAvailableThemes(event.themes, [theme]);
      return {
        ...next,
        connection: "connected",
        sessionId: event.sessionId,
        cwd: event.cwd,
        model: event.model,
        provider: event.provider,
        mode: event.mode,
        theme,
        availableThemes,
      };
    }
    case "user_message":
      appendOnce({ id: event.id, role: "user", text: event.text });
      break;
    case "assistant_start":
      appendOnce({
        id: event.id,
        role: "assistant",
        text: "",
        streaming: true,
      });
      break;
    case "assistant_delta": {
      const current = next.messages.find((item) => item.id === event.id);
      appendOnce({
        id: event.id,
        role: "assistant",
        text: (current?.text ?? "") + event.text,
        streaming: true,
      });
      break;
    }
    case "assistant_end":
      next.messages = next.messages.map((item) =>
        item.id === event.id ? { ...item, streaming: false } : item,
      );
      break;
    case "tool_start": {
      appendOnce({
        id: event.id,
        role: "tool",
        text: `${event.name}: ${event.summary}`,
      });
      next.toolActivities = upsertToolActivity(
        next.toolActivities,
        event.id,
        (existing) => ({
          ...(existing ?? {}),
          id: event.id,
          name: event.name,
          summary: event.summary,
          status: "running",
          ...(event.target !== undefined
            ? { target: event.target }
            : existing?.target !== undefined
              ? { target: existing.target }
              : {}),
        }),
      );
      break;
    }
    case "tool_update": {
      const current = next.messages.find((item) => item.id === event.id);
      appendOnce({
        id: event.id,
        role: "tool",
        text: current?.text
          ? `${current.text.split(LINE_BREAK)[0]}${LINE_BREAK}${event.summary}`
          : event.summary,
      });
      next.toolActivities = upsertToolActivity(
        next.toolActivities,
        event.id,
        (existing) =>
          existing
            ? { ...existing, summary: event.summary }
            : {
                id: event.id,
                name: "tool",
                summary: event.summary,
                status: "running",
              },
      );
      break;
    }
    case "tool_end": {
      const current = next.messages.find((item) => item.id === event.id);
      appendOnce({
        id: event.id,
        role: event.success ? "tool" : "error",
        text: current?.text
          ? `${current.text.split(LINE_BREAK)[0]}${LINE_BREAK}${event.summary}`
          : event.summary,
      });
      const status = toolActivityStatus(event.success, event.outcome);
      next.toolActivities = upsertToolActivity(
        next.toolActivities,
        event.id,
        (existing) =>
          existing
            ? { ...existing, summary: event.summary, status }
            : {
                id: event.id,
                name: "tool",
                summary: event.summary,
                status,
              },
      );
      break;
    }
    case "status":
      next.status = event.status;
      next.detail = event.detail ?? event.status;
      break;
    case "error":
      appendOnce({
        id: `error:${sequence}`,
        role: "error",
        text: event.message,
      });
      next.errors = appendError(next, {
        id: `error:${sequence}`,
        source: "backend",
        message: event.message,
        ...(event.code !== undefined ? { code: event.code } : {}),
        ...(event.detail !== undefined ? { detail: event.detail } : {}),
      });
      next.status = "error";
      next.detail = event.message;
      break;
    case "cancelled":
      next.status = "cancelled";
      next.detail = "Cancelled";
      break;
    case "approval_required":
      next.status = "approval";
      next.detail = event.prompt;
      next.approvalRequests = upsertApprovalRequest(
        next.approvalRequests,
        event.id,
        (existing) => ({
          ...(existing ?? {}),
          id: event.id,
          prompt: event.prompt,
          choices: [...event.choices],
          ...(event.stage !== undefined ? { stage: event.stage } : {}),
          ...(event.tool !== undefined ? { tool: event.tool } : {}),
          ...(event.target !== undefined ? { target: event.target } : {}),
          ...(event.reason !== undefined ? { reason: event.reason } : {}),
          ...(event.preview !== undefined ? { preview: event.preview } : {}),
          ...(event.diff !== undefined ? { diff: event.diff } : {}),
          ...(event.deletionChallenge !== undefined
            ? { deletionChallenge: event.deletionChallenge }
            : {}),
          resolved: undefined,
        }),
      );
      break;
    case "approval_resolved":
      next.approvalRequests = upsertApprovalRequest(
        next.approvalRequests,
        event.id,
        (existing) =>
          existing
            ? {
                ...existing,
                resolved: {
                  choice: event.choice,
                  status: event.status,
                  ...(event.message !== undefined
                    ? { message: event.message }
                    : {}),
                },
              }
            : {
                id: event.id,
                prompt: "Approval request",
                choices: [event.choice],
                resolved: {
                  choice: event.choice,
                  status: event.status,
                  ...(event.message !== undefined
                    ? { message: event.message }
                    : {}),
                },
              },
      );
      if (selectPendingApproval(next.approvalRequests) === null) {
        next.status = "idle";
        next.detail = "Approval resolved";
      } else {
        next.status = "approval";
      }
      break;
    case "session_updated":
      next.sessionId = event.sessionId;
      break;
    case "theme_updated": {
      next.theme = resolveThemeName(event.theme);
      if (event.themes !== undefined) {
        next.availableThemes = resolveAvailableThemes(event.themes, [
          next.theme,
        ]);
      }
      break;
    }
    case "final_report": {
      const report: Message = {
        id: event.id,
        role: "final_report",
        text: event.summary,
        success: event.success,
      };
      if (event.details !== undefined) report.details = event.details;
      appendOnce(report);
      break;
    }
    case "session_list":
      next.sessions = [...event.sessions];
      next.sessionsLoading = false;
      next.sessionsError = undefined;
      break;
    case "session_deleted": {
      next.sessions = next.sessions.filter(
        (session) => session.id !== event.sessionId,
      );
      if (next.sessionId === event.sessionId) next.sessionId = "";
      break;
    }
    case "command_result": {
      const result: CommandResult = {
        id: `command:${sequence}:${event.name}`,
        name: event.name,
        success: event.success,
        ...(event.output !== undefined ? { output: event.output } : {}),
        ...(event.error !== undefined ? { error: event.error } : {}),
        ...(event.exit !== undefined ? { exit: event.exit } : {}),
        ...(event.clear !== undefined ? { clear: event.clear } : {}),
      };
      next.commandResults = [...next.commandResults, result].slice(-20);
      if (event.exit === true) next.exitRequested = true;
      break;
    }
    case "shutdown_ack":
      // These surfaces are wired in later tasks (TASK-022+); they are
      // intentionally ignored by the message/theme reducer for now.
      break;
  }
  return next;
}
