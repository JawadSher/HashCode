import { describe, expect, it } from "vitest";
import { applyEvent, initialState, isAgentBusyStatus } from "./state";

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
});
