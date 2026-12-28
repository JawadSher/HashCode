import { describe, expect, it, vi } from "vitest";
import { initialState } from "../state";
import { createTransportActions, type BackendTransport } from "./useBackend";

function fakeTransport(): BackendTransport {
  return {
    start: vi.fn(async () => undefined),
    stop: vi.fn(),
    shutdown: vi.fn(async () => undefined),
    sendMessage: vi.fn(async () => undefined),
    sendApprovalResponse: vi.fn(async () => undefined),
    sendCancel: vi.fn(async () => undefined),
    sendCommand: vi.fn(async () => undefined),
    sendListSessions: vi.fn(async () => undefined),
    sendNewSession: vi.fn(async () => undefined),
    sendResumeSession: vi.fn(async () => undefined),
    sendDeleteSession: vi.fn(async () => undefined),
    getState: () => initialState,
  };
}

describe("TASK-026 backend actions", () => {
  it("routes injected transport actions without frontend business logic", async () => {
    const transport = fakeTransport();
    const actions = createTransportActions(transport);

    await actions.sendMessage("hello");
    await actions.sendCommand("theme", "opencode");
    await actions.sendApprovalResponse("a1", "reject");
    await actions.listSessions();
    await actions.newSession();
    await actions.resumeSession("s1");
    await actions.deleteSession("s2");
    await actions.sendCancel("stop");
    await actions.shutdown("exit command");

    expect(transport.sendMessage).toHaveBeenCalledWith("hello");
    expect(transport.sendCommand).toHaveBeenCalledWith("theme", "opencode");
    expect(transport.sendApprovalResponse).toHaveBeenCalledWith(
      "a1",
      "reject",
      undefined,
    );
    expect(transport.sendListSessions).toHaveBeenCalled();
    expect(transport.sendNewSession).toHaveBeenCalled();
    expect(transport.sendResumeSession).toHaveBeenCalledWith("s1");
    expect(transport.sendDeleteSession).toHaveBeenCalledWith("s2");
    expect(transport.sendCancel).toHaveBeenCalledWith("stop");
    expect(transport.shutdown).toHaveBeenCalledWith("exit command");
  });
});
