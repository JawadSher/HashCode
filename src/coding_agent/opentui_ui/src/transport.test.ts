import { describe, expect, it } from "vitest";

import {
  TransportClient,
  resolveBackendWorkingDirectory,
  type BackendEvent,
} from "./transport";

function waitFor(
  condition: () => boolean,
  timeoutMs = 3000,
  description = "condition",
): Promise<void> {
  return new Promise((resolve, reject) => {
    const started = Date.now();
    const check = () => {
      if (condition()) {
        resolve();
        return;
      }
      if (Date.now() - started >= timeoutMs) {
        reject(new Error(`timed out waiting for ${description}`));
        return;
      }
      setTimeout(check, 10);
    };
    check();
  });
}

function nodeClient(
  script: string,
  options: Partial<ConstructorParameters<typeof TransportClient>[0]> = {},
): TransportClient {
  return new TransportClient({
    backendCommand: process.execPath,
    backendArgs: ["-e", script],
    ...options,
  });
}

const CHILD_HELPERS = `
let seq = 0;
function send(payload, correlationId) {
  const envelope = {
    version: 1,
    sequence: seq++,
    messageId: "backend-" + seq,
    payload,
  };
  if (correlationId !== undefined) envelope.correlationId = correlationId;
  process.stdout.write(JSON.stringify(envelope) + "\\n");
}
let buffer = "";
let shutdownFrames = 0;
function onFrame(frame) {
  if (frame.payload.type === "send_message") {
    if (frame.payload.text === "/exit") {
      send(
        { type: "command_result", name: "exit", success: true, output: "Goodbye.", exit: true },
        frame.messageId,
      );
    } else {
      send(
        { type: "command_result", name: "help", success: true, output: "Commands" },
        frame.messageId,
      );
    }
  } else if (frame.payload.type === "shutdown") {
    shutdownFrames += 1;
    process.stderr.write(
      "shutdown-frame:" + JSON.stringify(frame.payload) + "\\n",
    );
    if (shutdownFrames > 1) process.stderr.write("duplicate-shutdown\\n");
  }
}
process.stdin.setEncoding("utf8");
process.stdin.on("data", (chunk) => {
  buffer += chunk;
  let newline = buffer.indexOf("\\n");
  while (newline !== -1) {
    const line = buffer.slice(0, newline).trim();
    buffer = buffer.slice(newline + 1);
    if (line.length > 0) onFrame(JSON.parse(line));
    newline = buffer.indexOf("\\n");
  }
});
`;

const GRACEFUL_SCRIPT = `${CHILD_HELPERS}
process.stdin.on("data", () => {});
const originalOnFrame = onFrame;
onFrame = function (frame) {
  if (frame.payload.type === "shutdown") {
    shutdownFrames += 1;
    process.stderr.write("shutdown-frame:" + JSON.stringify(frame.payload) + "\\n");
    send({ type: "shutdown_ack", reason: "ack:" + (frame.payload.reason ?? "") }, frame.messageId);
    setTimeout(() => process.exit(0), 20);
    return;
  }
  originalOnFrame(frame);
};
`;

describe("resolveBackendWorkingDirectory", () => {
  it("prefers an explicit transport cwd", () => {
    expect(
      resolveBackendWorkingDirectory("D:/explicit", {
        HASHCODE_PROJECT_ROOT: "D:/launch-directory",
      }),
    ).toBe("D:/explicit");
  });

  it("uses the installed launch directory when no cwd override is supplied", () => {
    expect(
      resolveBackendWorkingDirectory(undefined, {
        HASHCODE_PROJECT_ROOT: "D:/launch-directory",
      }),
    ).toBe("D:/launch-directory");
  });

  it("keeps the existing inherited cwd behavior for source development", () => {
    expect(resolveBackendWorkingDirectory(undefined, {})).toBeUndefined();
  });
});

describe("TransportClient graceful shutdown", () => {
  it("restarts the backend with persistent new and resume session arguments", async () => {
    const stderr: string[] = [];
    const events: BackendEvent[] = [];
    const script = `
let sequence = 0;
let buffer = "";
process.stderr.write("backend-args:" + process.argv.slice(1).filter((arg) => arg !== "--").join("|") + "\\n");
function send(payload, correlationId) {
  const frame = {
    version: 1,
    sequence: sequence++,
    messageId: "session-backend-" + sequence,
    payload,
    ...(correlationId ? { correlationId } : {}),
  };
  process.stdout.write(JSON.stringify(frame) + "\\n");
}
process.stdin.setEncoding("utf8");
process.stdin.on("data", (chunk) => {
  buffer += chunk;
  let newline = buffer.indexOf("\\n");
  while (newline !== -1) {
    const frame = JSON.parse(buffer.slice(0, newline));
    buffer = buffer.slice(newline + 1);
    if (frame.payload.type === "shutdown") {
      send({ type: "shutdown_ack", reason: "switching" }, frame.messageId);
      setTimeout(() => process.exit(0), 10);
    } else if (frame.payload.type === "list_sessions") {
      send({ type: "session_list", sessions: [] }, frame.messageId);
    }
    newline = buffer.indexOf("\\n");
  }
});
`;
    const client = nodeClient(script, {
      backendArgs: ["-e", script, "--"],
      onEvent: (event) => events.push(event),
      onStderr: (text) => stderr.push(text),
      shutdownTimeoutMs: 1000,
    });

    await client.start();
    await client.sendNewSession();
    await waitFor(() => stderr.join("").includes("backend-args:--new-session"));
    await waitFor(() => events.filter((event) => event.type === "session_list").length >= 1);
    await client.sendResumeSession("saved-session-1");
    await waitFor(() =>
      stderr.join("").includes("--session|saved-session-1"),
    );
    await waitFor(() => events.filter((event) => event.type === "session_list").length >= 2);
    await client.shutdown("test complete");

    expect(stderr.join("")).toContain("--new-session");
    expect(stderr.join("")).toContain("--session|saved-session-1");
    expect(events.filter((event) => event.type === "session_list")).toHaveLength(2);
  });

  it("rejects session switching while the graph is active", async () => {
    const errors: string[] = [];
    const script = `
let sequence = 0;
let buffer = "";
function send(payload, correlationId) {
  const frame = {
    version: 1,
    sequence: sequence++,
    messageId: "busy-backend-" + sequence,
    payload,
    ...(correlationId ? { correlationId } : {}),
  };
  process.stdout.write(JSON.stringify(frame) + "\\n");
}
send({ type: "status", status: "thinking" });
process.stdin.setEncoding("utf8");
process.stdin.on("data", (chunk) => {
  buffer += chunk;
  let newline = buffer.indexOf("\\n");
  while (newline !== -1) {
    const frame = JSON.parse(buffer.slice(0, newline));
    buffer = buffer.slice(newline + 1);
    if (frame.payload.type === "shutdown") {
      send({ type: "shutdown_ack" }, frame.messageId);
      setTimeout(() => process.exit(0), 10);
    }
    newline = buffer.indexOf("\\n");
  }
});
`;
    const client = nodeClient(script, {
      onError: (error) => errors.push(error.message),
      shutdownTimeoutMs: 1000,
    });
    await client.start();
    await waitFor(() => client.getState().status === "thinking");

    await expect(client.sendNewSession()).rejects.toThrow(
      "Cannot switch sessions while a task is active.",
    );
    expect(errors).toContain("Cannot switch sessions while a task is active.");
    await client.shutdown("test complete");
  });

  it("sends shutdown, waits for the correlated ack and exit, and is idempotent", async () => {
    const events: BackendEvent[] = [];
    const statuses: string[] = [];
    const stderr: string[] = [];
    const errors: string[] = [];
    const client = nodeClient(GRACEFUL_SCRIPT, {
      onEvent: (event) => events.push(event),
      onStatusChange: (status) => statuses.push(status),
      onStderr: (text) => stderr.push(text),
      onError: (error) => errors.push(error.message),
      shutdownTimeoutMs: 1000,
    });

    await client.start();
    await client.sendMessage("/help");
    await waitFor(
      () => events.some((event) => event.type === "command_result"),
      3000,
      "help command result",
    );
    expect(client.getState().exitRequested).toBe(false);

    const internals = client as unknown as {
      process: import("node:child_process").ChildProcess | null;
      childCleanup: unknown;
      ackWaiters: unknown[];
      exitWaiters: unknown[];
    };
    const child = internals.process;
    expect(child).not.toBeNull();

    const first = client.shutdown("exit command");
    const second = client.shutdown("duplicate");
    expect(second).toBe(first);
    await first;

    const ack = events.find((event) => event.type === "shutdown_ack");
    expect(ack).toEqual({ type: "shutdown_ack", reason: "ack:exit command" });
    expect(stderr.join("")).toContain(
      'shutdown-frame:{"type":"shutdown","reason":"exit command"}',
    );
    expect(stderr.join("")).not.toContain("duplicate-shutdown");
    expect(statuses).toContain("backend exited (code 0)");
    expect(errors).toEqual([]);

    expect(internals.process).toBeNull();
    expect(internals.childCleanup).toBeNull();
    expect(internals.ackWaiters).toEqual([]);
    expect(internals.exitWaiters).toEqual([]);
    expect(child?.listenerCount("exit")).toBe(0);
    expect(child?.listenerCount("close")).toBe(0);
    expect(child?.listenerCount("error")).toBe(0);
    expect(child?.stdout?.listenerCount("data")).toBe(0);
    expect(child?.stderr?.listenerCount("data")).toBe(0);
    client.stop();
  });

  it("falls back to forced termination when the backend ignores shutdown", async () => {
    const statuses: string[] = [];
    const errors: string[] = [];
    const stderr: string[] = [];
    const client = nodeClient(
      "process.stderr.write('ready\\n'); process.stdin.resume(); setInterval(() => {}, 1000);",
      {
        onStatusChange: (status) => statuses.push(status),
        onStderr: (text) => stderr.push(text),
        onError: (error) => errors.push(error.message),
        shutdownTimeoutMs: 200,
      },
    );

    await client.start();
    await waitFor(() => stderr.join("").includes("ready"), 3000, "ready child");
    const started = Date.now();
    await client.shutdown("timeout");
    const elapsed = Date.now() - started;

    expect(elapsed).toBeGreaterThanOrEqual(140);
    expect(elapsed).toBeLessThan(2500);
    expect(statuses.some((status) => status.startsWith("backend exited"))).toBe(
      true,
    );
    expect(errors).toEqual([]);
    const internals = client as unknown as { process: unknown; childCleanup: unknown };
    expect(internals.process).toBeNull();
    expect(internals.childCleanup).toBeNull();
  });

  it("still waits for process exit after an ack arrives", async () => {
    const events: BackendEvent[] = [];
    const statuses: string[] = [];
    const stderr: string[] = [];
    const script = `${CHILD_HELPERS}
onFrame = function (frame) {
  if (frame.payload.type === "shutdown") {
    send({ type: "shutdown_ack" }, frame.messageId);
  }
};
process.stderr.write("ready\\n"); process.stdin.resume(); setInterval(() => {}, 1000);
`;
    const client = nodeClient(script, {
      onEvent: (event) => events.push(event),
      onStatusChange: (status) => statuses.push(status),
      onStderr: (text) => stderr.push(text),
      shutdownTimeoutMs: 200,
    });

    await client.start();
    await waitFor(() => stderr.join("").includes("ready"), 3000, "ready child");
    const started = Date.now();
    await client.shutdown("ack-only");
    const elapsed = Date.now() - started;

    expect(events.some((event) => event.type === "shutdown_ack")).toBe(true);
    expect(elapsed).toBeGreaterThanOrEqual(140);
    expect(statuses.some((status) => status.startsWith("backend exited"))).toBe(
      true,
    );
  });

  it("does not treat an ack with a different correlation ID as matching", async () => {
    const events: BackendEvent[] = [];
    const statuses: string[] = [];
    const stderr: string[] = [];
    const script = `${CHILD_HELPERS}
onFrame = function (frame) {
  if (frame.payload.type === "shutdown") {
    process.stderr.write("received-shutdown\\n");
    send({ type: "shutdown_ack" }, "wrong-correlation-id");
  }
};
process.stderr.write("ready\\n"); process.stdin.resume(); setInterval(() => {}, 1000);
`;
    const client = nodeClient(script, {
      onEvent: (event) => events.push(event),
      onStatusChange: (status) => statuses.push(status),
      onStderr: (text) => stderr.push(text),
      shutdownTimeoutMs: 200,
    });

    await client.start();
    await waitFor(() => stderr.join("").includes("ready"), 3000, "ready child");
    const started = Date.now();
    await client.shutdown("wrong-ack");
    const elapsed = Date.now() - started;

    expect(stderr.join("")).toContain("received-shutdown");
    expect(events.some((event) => event.type === "shutdown_ack")).toBe(true);
    expect(elapsed).toBeGreaterThanOrEqual(140);
    expect(statuses.some((status) => status.startsWith("backend exited"))).toBe(
      true,
    );
  });

  it("resolves safely when the backend already exited", async () => {
    const statuses: string[] = [];
    const errors: string[] = [];
    const client = nodeClient("process.exit(0);", {
      onStatusChange: (status) => statuses.push(status),
      onError: (error) => errors.push(error.message),
      shutdownTimeoutMs: 250,
    });

    await client.start();
    await waitFor(
      () => statuses.some((status) => status.startsWith("backend exited")),
      3000,
      "backend exit",
    );
    await expect(client.shutdown("late")).resolves.toBeUndefined();
    await expect(client.shutdown("again")).resolves.toBeUndefined();
    expect(errors).toEqual([]);
  });

  it("resolves when shutdown is requested before starting", async () => {
    const client = new TransportClient();
    await expect(client.shutdown("never started")).resolves.toBeUndefined();
  });
});
