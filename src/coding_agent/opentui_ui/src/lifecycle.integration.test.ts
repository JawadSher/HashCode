import { describe, expect, it } from "vitest";
import { createShutdownLifecycle } from "./lifecycle";
import type { BackendEvent } from "./protocol";
import { TransportClient } from "./transport";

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

const FAKE_BACKEND = `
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
process.stdin.setEncoding("utf8");
process.stdin.on("data", (chunk) => {
  buffer += chunk;
  let newline = buffer.indexOf("\\n");
  while (newline !== -1) {
    const line = buffer.slice(0, newline).trim();
    buffer = buffer.slice(newline + 1);
    if (line.length > 0) handle(JSON.parse(line));
    newline = buffer.indexOf("\\n");
  }
});
function handle(frame) {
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
    process.stderr.write("backend-shutdown:" + (frame.payload.reason ?? "") + "\\n");
    send({ type: "shutdown_ack", reason: "bye" }, frame.messageId);
    setTimeout(() => process.exit(0), 10);
  }
}
`;

describe("exit-command frontend lifecycle integration", () => {
  it("only /exit triggers graceful backend shutdown and one renderer teardown", async () => {
    const events: BackendEvent[] = [];
    const stderr: string[] = [];
    const statuses: string[] = [];
    const errors: string[] = [];
    let destroyCount = 0;
    let triggered: Promise<void> | null = null;

    const client = new TransportClient({
      backendCommand: process.execPath,
      backendArgs: ["-e", FAKE_BACKEND],
      onEvent: (event) => {
        events.push(event);
        if (event.type === "command_result" && event.exit === true) {
          triggered = shutdown("exit command");
        }
      },
      onStatusChange: (status) => statuses.push(status),
      onStderr: (text) => stderr.push(text),
      onError: (error) => errors.push(error.message),
      shutdownTimeoutMs: 1000,
    });

    const shutdown = createShutdownLifecycle({
      shutdownBackend: (reason) => client.shutdown(reason),
      destroyRenderer: async () => {
        destroyCount += 1;
      },
    });

    await client.start();
    await client.sendMessage("/help");
    await waitFor(
      () => events.some((event) => event.type === "command_result"),
      3000,
      "help result",
    );
    expect(client.getState().commandResults[0]?.name).toBe("help");
    expect(client.getState().exitRequested).toBe(false);
    expect(destroyCount).toBe(0);
    expect(triggered).toBeNull();

    await client.sendMessage("/exit");
    await waitFor(
      () => client.getState().exitRequested && destroyCount === 1,
      3000,
      "exit lifecycle completion",
    );
    // Repeated exit signals reuse the same lifecycle promise.
    const repeated = shutdown("exit command");
    expect(triggered).not.toBeNull();
    expect(repeated).toBe(triggered);
    await repeated;

    expect(destroyCount).toBe(1);
    expect(client.getState().commandResults.map((result) => result.name)).toEqual([
      "help",
      "exit",
    ]);
    expect(events.some((event) => event.type === "shutdown_ack")).toBe(true);
    expect(stderr.join("")).toContain("backend-shutdown:exit command");
    expect(
      statuses.some((status) => status.startsWith("backend exited (code 0)")),
    ).toBe(true);
    expect(errors).toEqual([]);

    const internals = client as unknown as {
      process: unknown;
      childCleanup: unknown;
      ackWaiters: unknown[];
      exitWaiters: unknown[];
    };
    expect(internals.process).toBeNull();
    expect(internals.childCleanup).toBeNull();
    expect(internals.ackWaiters).toEqual([]);
    expect(internals.exitWaiters).toEqual([]);
  });
});
