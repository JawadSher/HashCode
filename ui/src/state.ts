import type { BackendEvent } from "./protocol";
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

export type AppState = {
  messages: Message[];
  status: string;
  detail: string;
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
  sessionId: "",
  cwd: "",
  model: "",
  provider: "",
  mode: "build",
  theme: DEFAULT_THEME_NAME,
  availableThemes: [...THEME_NAMES],
  lastSequence: -1,
};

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
    case "tool_start":
      appendOnce({
        id: event.id,
        role: "tool",
        text: `${event.name}: ${event.summary}`,
      });
      break;
    case "tool_update": {
      const current = next.messages.find((item) => item.id === event.id);
      appendOnce({
        id: event.id,
        role: "tool",
        text: current?.text
          ? `${current.text.split(LINE_BREAK)[0]}${LINE_BREAK}${event.summary}`
          : event.summary,
      });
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
    case "session_deleted":
    case "command_result":
    case "shutdown_ack":
      // These surfaces are wired in later tasks (TASK-022+); they are
      // intentionally ignored by the message/theme reducer for now.
      break;
  }
  return next;
}
