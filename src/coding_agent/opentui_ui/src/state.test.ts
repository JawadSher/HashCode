import { describe, expect, it } from "vitest";
import {
  MAX_ERROR_HISTORY,
  applyEvent,
  dismissAppError,
  initialState,
  isAgentBusyStatus,
  recordAppError,
  selectLatestError,
  selectPendingApproval,
  selectResolvedApproval,
  selectRunningToolActivities,
  setConnectionStatus,
} from "./state";

describe("applyEvent", () => {
  it("ignores repeated and out-of-order protocol sequence numbers", () => {
    const first = applyEvent(initialState, 4, { type: "user_message", id: "u1", text: "hello" });
    const duplicate = applyEvent(first, 4, { type: "user_message", id: "u1", text: "hello again" });
    const older = applyEvent(first, 3, { type: "user_message", id: "u0", text: "late" });

    expect(duplicate).toBe(first);
    expect(older).toBe(first);
    expect(first.messages).toEqual([{ id: "u1", role: "user", text: "hello" }]);
  });

  it("updates one assistant message as stream deltas arrive", () => {
    const started = applyEvent(initialState, 0, { type: "assistant_start", id: "a1" });
    const partial = applyEvent(started, 1, { type: "assistant_delta", id: "a1", text: "Hello" });
    const complete = applyEvent(partial, 2, { type: "assistant_delta", id: "a1", text: " world" });
    const ended = applyEvent(complete, 3, { type: "assistant_end", id: "a1" });

    expect(ended.messages).toEqual([{ id: "a1", role: "assistant", text: "Hello world", streaming: false }]);
  });

  it("preserves event order and does not duplicate messages by stable ID", () => {
    const user = applyEvent(initialState, 0, { type: "user_message", id: "u1", text: "fix it" });
    const assistant = applyEvent(user, 1, { type: "assistant_start", id: "a1" });
    const duplicateStart = applyEvent(assistant, 2, { type: "assistant_start", id: "a1" });

    expect(duplicateStart.messages.map(({ id }) => id)).toEqual(["u1", "a1"]);
    expect(duplicateStart.messages[0].text).toBe("fix it");
  });

  it("stores final reports with summary, details, and outcome", () => {
    const state = applyEvent(initialState, 0, {
      type: "final_report",
      id: "r1",
      summary: "Task complete",
      details: "All checks passed",
      success: true,
    });

    expect(state.messages).toEqual([
      {
        id: "r1",
        role: "final_report",
        text: "Task complete",
        details: "All checks passed",
        success: true,
      },
    ]);
  });

  it("classifies busy agent statuses for composer submission gating", () => {
    for (const status of ["thinking", "responding", "tool", "approval"]) {
      expect(isAgentBusyStatus(status)).toBe(true);
    }
    for (const status of ["idle", "error", "cancelled", ""]) {
      expect(isAgentBusyStatus(status)).toBe(false);
    }
  });

  it("marks the connection connected when hello arrives", () => {
    expect(initialState.connection).toBe("connecting");
    const connected = applyEvent(initialState, 0, {
      type: "hello",
      sessionId: "s1",
      cwd: "D:/demo",
      model: "model",
      provider: "provider",
      mode: "build",
    });
    expect(connected.connection).toBe("connected");
    expect(connected.status).toBe("idle");
  });

  it("stores approval requests and resolution correlation", () => {
    const required = applyEvent(initialState, 0, {
      type: "approval_required",
      id: "approval-1",
      prompt: "Allow deleting demo.txt?",
      choices: ["once", "reject"],
      stage: "delete_file",
      tool: "delete",
      target: "demo.txt",
      deletionChallenge: { kind: "file", expectedText: "yes" },
    });

    expect(selectPendingApproval(required.approvalRequests)?.id).toBe(
      "approval-1",
    );
    expect(required.status).toBe("approval");

    const resolved = applyEvent(required, 1, {
      type: "approval_resolved",
      id: "approval-1",
      choice: "reject",
      status: "rejected",
      message: "Declined",
    });
    expect(selectPendingApproval(resolved.approvalRequests)).toBeNull();
    expect(selectResolvedApproval(resolved.approvalRequests)?.resolved).toEqual({
      choice: "reject",
      status: "rejected",
      message: "Declined",
    });
    expect(resolved.status).toBe("idle");
  });

  it("stores session lists, command results, and session deletion", () => {
    const listed = applyEvent(initialState, 0, {
      type: "session_list",
      sessions: [
        { id: "s1", active: true, title: "One" },
        { id: "s2", title: "Two" },
      ],
    });
    expect(listed.sessions.map((session) => session.id)).toEqual(["s1", "s2"]);

    const command = applyEvent(listed, 1, {
      type: "command_result",
      name: "help",
      success: true,
      output: "Commands",
    });
    expect(command.commandResults).toEqual([
      {
        id: "command:1:help",
        name: "help",
        success: true,
        output: "Commands",
      },
    ]);
    expect(command.exitRequested).toBe(false);

    const deleted = applyEvent(command, 2, {
      type: "session_deleted",
      sessionId: "s2",
      message: "deleted",
    });
    expect(deleted.sessions.map((session) => session.id)).toEqual(["s1"]);
  });

  it("records a command exit signal without dropping the command result", () => {
    expect(initialState.exitRequested).toBe(false);

    const exited = applyEvent(initialState, 0, {
      type: "command_result",
      name: "exit",
      success: true,
      output: "Goodbye.",
      exit: true,
    });

    expect(exited.exitRequested).toBe(true);
    expect(exited.commandResults).toEqual([
      {
        id: "command:0:exit",
        name: "exit",
        success: true,
        output: "Goodbye.",
        exit: true,
      },
    ]);

    const repeated = applyEvent(exited, 1, {
      type: "command_result",
      name: "exit",
      success: true,
      exit: true,
    });
    expect(repeated.exitRequested).toBe(true);
    expect(repeated.commandResults).toHaveLength(2);
  });

  it("does not request exit for ordinary command results", () => {
    const help = applyEvent(initialState, 0, {
      type: "command_result",
      name: "help",
      success: true,
      exit: false,
    });
    const failedExitNamed = applyEvent(help, 1, {
      type: "command_result",
      name: "exit",
      success: false,
      error: "not handled",
    });

    expect(failedExitNamed.exitRequested).toBe(false);
    expect(failedExitNamed.commandResults).toHaveLength(2);
  });

  it("tracks tool activity lifecycle by stable ID in first-appearance order", () => {
    const started = applyEvent(initialState, 0, {
      type: "tool_start",
      id: "t1",
      name: "read_file",
      summary: "Reading parser",
      target: "src/parser.ts",
    });
    const second = applyEvent(started, 1, {
      type: "tool_start",
      id: "t2",
      name: "grep",
      summary: "Searching",
    });
    const updated = applyEvent(second, 2, {
      type: "tool_update",
      id: "t1",
      summary: "Read 120 lines",
    });
    const ended = applyEvent(updated, 3, {
      type: "tool_end",
      id: "t2",
      summary: "3 matches",
      success: true,
      outcome: "blocked",
    });

    expect(ended.toolActivities).toEqual([
      {
        id: "t1",
        name: "read_file",
        summary: "Read 120 lines",
        target: "src/parser.ts",
        status: "running",
      },
      {
        id: "t2",
        name: "grep",
        summary: "3 matches",
        status: "blocked",
      },
    ]);
    expect(ended.toolActivities.map(({ id }) => id)).toEqual(["t1", "t2"]);
    expect(selectRunningToolActivities(ended.toolActivities).map(({ id }) => id)).toEqual([
      "t1",
    ]);

    const finished = applyEvent(ended, 4, {
      type: "tool_end",
      id: "t1",
      summary: "Read complete",
      success: true,
    });
    expect(finished.toolActivities[0]).toMatchObject({
      id: "t1",
      summary: "Read complete",
      status: "completed",
    });
    expect(finished.toolActivities.map(({ id }) => id)).toEqual(["t1", "t2"]);
  });

  it("maps tool end outcomes to terminal activity statuses", () => {
    const cases = [
      [{ success: true }, "completed"],
      [{ success: false }, "failed"],
      [{ success: false, outcome: "denied" }, "denied"],
      [{ success: false, outcome: "blocked" }, "blocked"],
      [{ success: false, outcome: "cancelled" }, "cancelled"],
    ] as const;
    let state = applyEvent(initialState, 0, {
      type: "tool_start",
      id: "t1",
      name: "write_file",
      summary: "Writing",
    });
    let sequence = 1;
    for (const [end, expected] of cases) {
      const ended = applyEvent(state, sequence++, {
        type: "tool_end",
        id: "t1",
        summary: `result ${expected}`,
        ...end,
      });
      expect(ended.toolActivities[0].status).toBe(expected);
      state = applyEvent(ended, sequence++, {
        type: "tool_start",
        id: "t1",
        name: "write_file",
        summary: "Writing again",
      });
    }
  });

  it("creates a placeholder activity for an unknown update/end ID", () => {
    const updated = applyEvent(initialState, 0, {
      type: "tool_update",
      id: "late",
      summary: "late update",
    });
    expect(updated.toolActivities).toEqual([
      {
        id: "late",
        name: "tool",
        summary: "late update",
        status: "running",
      },
    ]);

    const ended = applyEvent(initialState, 0, {
      type: "tool_end",
      id: "late-end",
      summary: "late end",
      success: false,
      outcome: "failed",
    });
    expect(ended.toolActivities).toEqual([
      {
        id: "late-end",
        name: "tool",
        summary: "late end",
        status: "failed",
      },
    ]);
  });

  it("records backend errors, selects the latest, and supports dismissal", () => {
    const first = applyEvent(initialState, 0, {
      type: "error",
      message: "first failure",
      code: "E1",
      detail: "extra detail",
    });
    expect(first.status).toBe("error");
    expect(first.errors).toEqual([
      {
        id: "error:0",
        source: "backend",
        message: "first failure",
        code: "E1",
        detail: "extra detail",
      },
    ]);
    expect(selectLatestError(first)?.message).toBe("first failure");

    const second = applyEvent(first, 1, {
      type: "error",
      message: "second failure",
    });
    expect(selectLatestError(second)?.id).toBe("error:1");
    expect(second.messages.map(({ id }) => id)).toEqual(["error:0", "error:1"]);

    const dismissedLatest = dismissAppError(second);
    expect(dismissedLatest.errors.map(({ id }) => id)).toEqual(["error:0"]);
    expect(dismissAppError(dismissedLatest, "missing")).toBe(dismissedLatest);
    expect(dismissAppError(
      {
        ...second,
        errors: [],
      },
    ).errors).toEqual([]);
  });

  it("records connection/protocol errors and bounds error history", () => {
    let state = setConnectionStatus(initialState, "connected");
    expect(setConnectionStatus(state, "connected")).toBe(state);
    expect(setConnectionStatus(state, "disconnected").connection).toBe(
      "disconnected",
    );

    const protocol = recordAppError(state, {
      id: "protocol-1",
      source: "protocol",
      message: "bad frame",
    });
    expect(protocol.connection).toBe("connected");
    expect(protocol.errors[0].source).toBe("protocol");

    const connection = recordAppError(state, {
      source: "connection",
      message: "backend exited",
    });
    expect(connection.connection).toBe("error");
    expect(selectLatestError(connection)?.source).toBe("connection");

    let many = state;
    for (let i = 0; i < MAX_ERROR_HISTORY + 5; i += 1) {
      many = recordAppError(many, {
        id: `err-${i}`,
        source: "backend",
        message: `failure ${i}`,
      });
    }
    expect(many.errors).toHaveLength(MAX_ERROR_HISTORY);
    expect(many.errors[0].id).toBe("err-5");
    expect(selectLatestError(many)?.id).toBe(`err-${MAX_ERROR_HISTORY + 4}`);
  });
});
