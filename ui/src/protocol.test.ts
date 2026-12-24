import { describe, expect, it } from "vitest";
import {
  PROTOCOL_VERSION,
  ProtocolValidationError,
  decodeBackendEventLine,
  decodeFrontendCommandLine,
  decodeLine,
  encodeBackendEvent,
  encodeFrontendCommand,
  encodeLine,
  parseProtocolLine,
  validateBackendEvent,
  validateEnvelope,
  validateFrontendCommand,
  validatePayload,
  validateSequence,
  type BackendEvent,
  type FrontendCommand,
} from "./protocol";

const backendEvents: BackendEvent[] = [
  {
    type: "hello",
    sessionId: "session-1",
    cwd: "D:\\project",
    model: "llama-3.3",
    provider: "groq",
    mode: "build",
    theme: "opencode",
    themes: ["opencode", "nord"],
  },
  { type: "user_message", id: "u1", text: "fix the bug" },
  { type: "assistant_start", id: "a1" },
  { type: "assistant_delta", id: "a1", text: "Hello\nworld" },
  { type: "assistant_end", id: "a1" },
  { type: "tool_start", id: "t1", name: "read_file", summary: "Reading a.ts", target: "a.ts" },
  { type: "tool_update", id: "t1", summary: "Reading a.ts (50%)" },
  { type: "tool_end", id: "t1", summary: "Read a.ts", success: true, outcome: "completed" },
  {
    type: "approval_required",
    id: "approval-1",
    prompt: "Allow this change?",
    choices: ["once", "session", "reject"],
    stage: "edit",
    tool: "write_file",
    target: "a.ts",
    reason: "outside allowed path",
    preview: "preview",
    diff: "--- a.ts\n+++ a.ts",
    deletionChallenge: { kind: "project", expectedText: "DELETE demo", prompt: "Type DELETE demo" },
  },
  { type: "approval_resolved", id: "approval-1", choice: "once", status: "approved", message: "allowed" },
  { type: "status", status: "thinking", detail: "Thinking" },
  { type: "session_updated", sessionId: "session-1" },
  {
    type: "session_list",
    sessions: [
      {
        id: "session-1",
        active: true,
        cwd: "D:\\project",
        title: "Demo",
        updatedAt: "2026-12-24T00:00:00Z",
        messageCount: 2,
      },
    ],
  },
  { type: "session_deleted", sessionId: "session-2", message: "Deleted" },
  { type: "theme_updated", theme: "dracula", themes: ["dracula", "nord"] },
  { type: "command_result", name: "help", success: true, output: "commands", exit: false, clear: false },
  { type: "error", message: "boom", code: "E_TEST", detail: "details" },
  { type: "cancelled", reason: "user cancelled" },
  { type: "final_report", id: "report-1", summary: "Done", details: "Details", success: true },
  { type: "shutdown_ack", reason: "bye" },
];

const frontendCommands: FrontendCommand[] = [
  { type: "send_message", text: "hello" },
  { type: "approval_response", id: "approval-1", choice: "once", confirmation: "DELETE demo" },
  { type: "cancel", reason: "user" },
  { type: "command", name: "theme", argument: "dracula" },
  { type: "list_sessions" },
  { type: "new_session" },
  { type: "resume_session", sessionId: "session-1" },
  { type: "delete_session", sessionId: "session-2" },
  { type: "shutdown", reason: "done" },
];

const backendResponseTypes = new Set(["command_result", "session_list", "session_deleted", "shutdown_ack"]);

describe("protocol schema and framing", () => {
  it("round-trips every backend event with a single JSONL line and metadata", () => {
    backendEvents.forEach((event, sequence) => {
      const options = {
        messageId: `backend-${sequence}-${event.type}`,
        ...(backendResponseTypes.has(event.type) ? { correlationId: "frontend-request-1" } : {}),
      };
      const line = encodeBackendEvent(sequence, event, options);

      expect(line.endsWith("\n")).toBe(true);
      expect(line.slice(0, -1).includes("\n")).toBe(false);
      expect(line.slice(0, -1).includes("\r")).toBe(false);

      const decoded = decodeBackendEventLine(line);
      expect(decoded).toEqual({
        version: PROTOCOL_VERSION,
        sequence,
        messageId: options.messageId,
        ...(options.correlationId ? { correlationId: options.correlationId } : {}),
        payload: event,
      });
    });
  });

  it("round-trips every frontend command with correlation for approval responses", () => {
    frontendCommands.forEach((command, sequence) => {
      const options = {
        messageId: `frontend-${sequence}-${command.type}`,
        ...(command.type === "approval_response" ? { correlationId: "backend-approval-1" } : {}),
      };
      const line = encodeFrontendCommand(sequence, command, options);

      expect(line.endsWith("\n")).toBe(true);
      expect(line.slice(0, -1).includes("\n")).toBe(false);

      const decoded = decodeFrontendCommandLine(line);
      expect(decoded?.payload).toEqual(command);
      expect(decoded?.messageId).toBe(options.messageId);
      if (command.type === "approval_response") {
        expect(decoded?.correlationId).toBe("backend-approval-1");
      }
    });
  });

  it("escapes CR/LF inside text fields and still decodes the original value", () => {
    const text = "first line\nsecond line\r\nthird line";
    const line = encodeLine(0, { type: "send_message", text }, { messageId: "m1" });
    expect(line.slice(0, -1).split("\n")).toHaveLength(1);
    expect(line.slice(0, -1).includes("\r")).toBe(false);
    expect(decodeFrontendCommandLine(line)?.payload).toEqual({ type: "send_message", text });
  });

  it("generates a deterministic fallback message id when omitted", () => {
    const a = encodeLine(0, { type: "status", status: "idle" });
    const b = encodeLine(0, { type: "status", status: "idle" });
    expect(a).toBe(b);
    expect(decodeBackendEventLine(a)?.messageId).toBe("msg-0-status");
  });
});

describe("malformed and invalid frames", () => {
  it("rejects malformed JSON and non-object envelopes without throwing", () => {
    expect(decodeLine("")).toBeUndefined();
    expect(decodeLine("   ")).toBeUndefined();
    expect(decodeLine("not json")).toBeUndefined();
    expect(decodeLine("[]")).toBeUndefined();
    expect(decodeLine("null")).toBeUndefined();
    expect(decodeLine('"hello"')).toBeUndefined();

    for (const line of ["", "not json", "[]", "{}"]) {
      const result = parseProtocolLine(line);
      expect(result.ok).toBe(false);
    }
  });

  it("rejects wrong version, invalid sequence, and invalid envelope metadata", () => {
    const valid = { version: 1, sequence: 0, messageId: "m1", payload: { type: "status", status: "idle" } };
    const invalidEnvelopes: unknown[] = [
      { ...valid, version: 2 },
      { ...valid, version: "1" },
      { ...valid, sequence: -1 },
      { ...valid, sequence: 1.5 },
      { ...valid, sequence: "0" },
      { ...valid, sequence: Number.NaN },
      { ...valid, messageId: "" },
      { ...valid, messageId: "   " },
      { ...valid, correlationId: "" },
      { ...valid, correlationId: 42 },
      { version: 1, sequence: 0, messageId: "m1" },
      { ...valid, payload: null },
      { ...valid, payload: { type: "unknown_type" } },
    ];
    for (const envelope of invalidEnvelopes) {
      expect(validateEnvelope(envelope).ok).toBe(false);
      expect(decodeLine(JSON.stringify(envelope))).toBeUndefined();
    }
  });

  it("enforces direction-specific validation and identifies the expected direction", () => {
    const backendLine = encodeBackendEvent(0, { type: "status", status: "idle" }, { messageId: "b0" });
    const frontendLine = encodeFrontendCommand(0, { type: "cancel" }, { messageId: "f0" });
    expect(decodeBackendEventLine(frontendLine)).toBeUndefined();
    expect(decodeFrontendCommandLine(backendLine)).toBeUndefined();
    expect(decodeBackendEventLine(backendLine)?.payload.type).toBe("status");
    expect(decodeFrontendCommandLine(frontendLine)?.payload.type).toBe("cancel");

    expect(validatePayload({ type: "status", status: "idle" }, "backend").ok).toBe(true);
    expect(validatePayload({ type: "status", status: "idle" }, "frontend").ok).toBe(false);
    expect(validatePayload({ type: "cancel" }, "frontend").ok).toBe(true);
    expect(validatePayload({ type: "cancel" }, "backend").ok).toBe(false);
    expect(validatePayload({ type: "nope" }).ok).toBe(false);
    expect(validatePayload(null).ok).toBe(false);
  });

  it("rejects representative invalid backend event payloads", () => {
    const invalidEvents: unknown[] = [
      { type: "hello", sessionId: "s1", cwd: "D:\\project", model: "m", provider: "p" },
      { type: "hello", sessionId: "", cwd: "D:\\project", model: "m", provider: "p", mode: "build" },
      { type: "user_message", id: "u1", text: "" },
      { type: "assistant_delta", id: "a1", text: 42 },
      { type: "tool_end", id: "t1", summary: "done", success: "yes" },
      { type: "tool_end", id: "t1", summary: "done", success: false, outcome: "exploded" },
      { type: "approval_required", id: "ap1", prompt: "Allow?", choices: [] },
      { type: "approval_required", id: "ap1", prompt: "Allow?", choices: ["yes"] },
      {
        type: "approval_required",
        id: "ap1",
        prompt: "Allow?",
        choices: ["once"],
        deletionChallenge: { kind: "folder", expectedText: "" },
      },
      { type: "status", status: "busy" },
      { type: "session_list", sessions: "not-an-array" },
      { type: "session_list", sessions: [{ active: true }] },
      { type: "theme_updated", theme: "" },
      { type: "command_result", name: "help", success: "true" },
      { type: "command_result", name: "Bad Name", success: true },
      { type: "error", message: "" },
      { type: "final_report", id: "r1", summary: "Done" },
      { type: "shutdown_ack", reason: 123 },
      { type: "unknown_type" },
    ];
    for (const event of invalidEvents) {
      expect(validateBackendEvent(event).ok).toBe(false);
    }
  });

  it("rejects representative invalid frontend command payloads", () => {
    const invalidCommands: unknown[] = [
      { type: "send_message", text: "" },
      { type: "send_message", text: "   " },
      { type: "approval_response", id: "ap1", choice: "always" },
      { type: "approval_response", id: "", choice: "once" },
      { type: "command", name: "" },
      { type: "command", name: "/help" },
      { type: "command", name: "help", argument: 5 },
      { type: "resume_session", sessionId: "" },
      { type: "delete_session" },
      { type: "shutdown", reason: false },
      { type: "unknown_command" },
    ];
    for (const command of invalidCommands) {
      expect(validateFrontendCommand(command).ok).toBe(false);
    }
  });

  it("requires correlation ids on response messages and rejects missing/blank ids", () => {
    const commandResult = { type: "command_result", name: "help", success: true } as const;
    const withCorrelation = encodeBackendEvent(0, commandResult, {
      messageId: "b1",
      correlationId: "f1",
    });
    expect(decodeBackendEventLine(withCorrelation)?.correlationId).toBe("f1");

    expect(() => encodeBackendEvent(0, commandResult, { messageId: "b1" })).toThrow(ProtocolValidationError);
    expect(() =>
      encodeBackendEvent(0, commandResult, { messageId: "b1", correlationId: "   " }),
    ).toThrow(ProtocolValidationError);

    for (const type of ["session_list", "session_deleted", "shutdown_ack"] as const) {
      const payload: BackendEvent =
        type === "session_list"
          ? { type, sessions: [] }
          : type === "session_deleted"
            ? { type, sessionId: "s1" }
            : { type };
      expect(() => encodeBackendEvent(0, payload, { messageId: "b1" })).toThrow(ProtocolValidationError);
      expect(
        decodeBackendEventLine(
          JSON.stringify({ version: 1, sequence: 0, messageId: "b1", payload }),
        ),
      ).toBeUndefined();
      expect(
        decodeBackendEventLine(
          JSON.stringify({ version: 1, sequence: 0, messageId: "b1", correlationId: "f1", payload }),
        )?.payload.type,
      ).toBe(type);
    }

    const approvalResponse = { type: "approval_response", id: "ap1", choice: "once" } as const;
    expect(() => encodeFrontendCommand(0, approvalResponse, { messageId: "f1" })).toThrow(
      ProtocolValidationError,
    );
    expect(() =>
      encodeFrontendCommand(0, approvalResponse, { messageId: "f1", correlationId: "b1" }),
    ).not.toThrow();
    expect(
      decodeFrontendCommandLine(
        JSON.stringify({ version: 1, sequence: 0, messageId: "f1", payload: approvalResponse }),
      ),
    ).toBeUndefined();
    expect(
      decodeFrontendCommandLine(
        JSON.stringify({
          version: 1,
          sequence: 0,
          messageId: "f1",
          correlationId: "b1",
          payload: approvalResponse,
        }),
      )?.payload,
    ).toEqual(approvalResponse);
  });
});

describe("sequence ordering", () => {
  it("accepts zero and strictly increasing safe integers", () => {
    expect(validateSequence(0)).toEqual({ ok: true, value: 0 });
    expect(validateSequence(1, 0)).toEqual({ ok: true, value: 1 });
    expect(validateSequence(10, 9)).toEqual({ ok: true, value: 10 });
  });

  it("rejects non-integers, negatives, and non-monotonic sequences", () => {
    for (const sequence of [-1, 1.5, Number.NaN, Number.POSITIVE_INFINITY, "0", null, undefined]) {
      expect(validateSequence(sequence).ok).toBe(false);
    }
    expect(validateSequence(4, 4).ok).toBe(false);
    expect(validateSequence(3, 4).ok).toBe(false);
  });

  it("enforces monotonic ordering when validateEnvelope/decodeLine receives lastSequence", () => {
    const lineFor = (sequence: number) =>
      JSON.stringify({
        version: PROTOCOL_VERSION,
        sequence,
        messageId: `m-${sequence}`,
        payload: { type: "status", status: "idle" },
      });

    expect(validateEnvelope(JSON.parse(lineFor(0)), { lastSequence: -1 }).ok).toBe(true);
    expect(validateEnvelope(JSON.parse(lineFor(5)), { lastSequence: 5 }).ok).toBe(false);
    expect(validateEnvelope(JSON.parse(lineFor(4)), { lastSequence: 5 }).ok).toBe(false);
    expect(decodeLine(lineFor(5), { lastSequence: 5 })).toBeUndefined();
    expect(decodeLine(lineFor(6), { lastSequence: 5 })?.sequence).toBe(6);
  });

  it("rejects invalid sequences during encoding", () => {
    for (const sequence of [-1, 1.5, Number.NaN]) {
      expect(() => encodeLine(sequence, { type: "status", status: "idle" })).toThrow(
        ProtocolValidationError,
      );
    }
    expect(() =>
      encodeLine(0, { type: "status", status: "idle" }, { messageId: "" }),
    ).toThrow(ProtocolValidationError);
    expect(() =>
      encodeLine(0, { type: "unknown" } as never),
    ).toThrow(ProtocolValidationError);
  });
});
