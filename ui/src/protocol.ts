export const PROTOCOL_VERSION = 1 as const;

export type BackendEvent =
  | { type: "hello"; version: 1; sessionId: string; cwd: string; model: string; provider: string; mode: string }
  | { type: "user_message"; id: string; text: string }
  | { type: "assistant_start"; id: string }
  | { type: "assistant_delta"; id: string; text: string }
  | { type: "assistant_end"; id: string }
  | { type: "tool_start"; id: string; name: string; summary: string }
  | { type: "tool_update"; id: string; summary: string }
  | { type: "tool_end"; id: string; summary: string; success: boolean }
  | { type: "approval_required"; id: string; prompt: string; choices: string[] }
  | { type: "status"; status: "idle" | "thinking" | "responding" | "tool" | "approval" | "error" | "cancelled"; detail?: string }
  | { type: "session_updated"; sessionId: string }
  | { type: "error"; message: string }
  | { type: "cancelled" };

export type FrontendCommand =
  | { type: "send_message"; text: string }
  | { type: "cancel" }
  | { type: "approval_response"; id: string; choice: string }
  | { type: "command"; name: "help" | "undo" | "clear" | "model" | "mode"; argument?: string }
  | { type: "shutdown" };

export type Envelope<T> = { version: typeof PROTOCOL_VERSION; sequence: number; payload: T };

export function decodeLine<T>(line: string): Envelope<T> | undefined {
  let raw: unknown;
  try {
    raw = JSON.parse(line);
  } catch {
    return undefined;
  }
  if (!raw || typeof raw !== "object") return undefined;
  const value = raw as Partial<Envelope<T>>;
  if (value.version !== PROTOCOL_VERSION || !Number.isSafeInteger(value.sequence) || value.sequence! < 0 || !value.payload) return undefined;
  return value as Envelope<T>;
}

export function encodeLine<T>(sequence: number, payload: T): string {
  return `${JSON.stringify({ version: PROTOCOL_VERSION, sequence, payload })}\n`;
}
