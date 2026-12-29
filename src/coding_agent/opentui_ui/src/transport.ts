// TASK-016: Frontend transport client with JSONL framing and process lifecycle.
// TASK-028: Graceful shutdown waits for the correlated shutdown_ack and
// backend process exit with a bounded timeout before falling back to forced
// termination. Also launches the Python backend child process, parses JSONL
// stdout with partial frame handling, validates messages, writes sequenced
// frontend commands, and correlates approval responses back to the backend
// envelope that requested them.

import { spawn, type ChildProcess } from "node:child_process";
import {
  decodeBackendEventLine,
  encodeFrontendCommand,
  validateBackendEvent,
  type BackendEvent,
  type FrontendCommand,
} from "./protocol";
import {
  applyEvent,
  initialState,
  isAgentBusyStatus,
  type AppState,
} from "./state";

export const DEFAULT_SHUTDOWN_TIMEOUT_MS = 5000;
export const FORCE_KILL_TIMEOUT_MS = 2000;

export interface TransportOptions {
  onEvent?: (event: BackendEvent) => void;
  onStatusChange?: (status: string) => void;
  onError?: (error: Error) => void;
  onStderr?: (text: string) => void;
  /** Override the backend executable (TASK-026 supplies install-aware config). */
  backendCommand?: string;
  /** Override backend arguments; defaults to `python -m coding_agent.backend`. */
  backendArgs?: readonly string[];
  cwd?: string;
  env?: NodeJS.ProcessEnv;
  /** Maximum wait for shutdown_ack and process exit during graceful shutdown. */
  shutdownTimeoutMs?: number;
}

export type { BackendEvent, AppState };

const DEFAULT_BACKEND_COMMAND = "python";
const DEFAULT_BACKEND_ARGS = ["-m", "coding_agent.backend"] as const;

export function resolveBackendWorkingDirectory(
  optionCwd?: string,
  environment: NodeJS.ProcessEnv = process.env,
): string | undefined {
  return optionCwd ?? environment.HASHCODE_PROJECT_ROOT;
}

export class TransportClient {
  private process: ChildProcess | null = null;
  private readonly options: TransportOptions;
  private readonly onEvent: ((event: BackendEvent) => void) | null;
  private readonly onStatusChange: ((status: string) => void) | null;
  private readonly onError: ((error: Error) => void) | null;
  private readonly onStderr: ((text: string) => void) | null;
  private readonly shutdownTimeoutMs: number;
  private lastSequence = -1;
  private nextSequence = 0;
  private stdoutBuffer = "";
  private connecting = false;
  private stopping = false;
  private state: AppState = initialState;
  /** Maps backend approval payload ids to their protocol message ids. */
  private readonly approvalMessageIds = new Map<string, string>();
  private shutdownPromise: Promise<void> | null = null;
  private shutdownRequestId: string | null = null;
  private shutdownAcked = false;
  private ackWaiters: Array<() => void> = [];
  private exitWaiters: Array<() => void> = [];
  private childCleanup: (() => void) | null = null;
  private sessionArguments: string[] = [];
  private sessionSwitchPromise: Promise<void> | null = null;

  constructor(options: TransportOptions = {}) {
    this.options = options;
    this.onEvent = options.onEvent ?? null;
    this.onStatusChange = options.onStatusChange ?? null;
    this.onError = options.onError ?? null;
    this.onStderr = options.onStderr ?? null;
    this.shutdownTimeoutMs =
      options.shutdownTimeoutMs !== undefined &&
      Number.isFinite(options.shutdownTimeoutMs) &&
      options.shutdownTimeoutMs >= 0
        ? options.shutdownTimeoutMs
        : DEFAULT_SHUTDOWN_TIMEOUT_MS;
  }

  async start(): Promise<void> {
    if (this.connecting || this.process !== null) return;
    this.connecting = true;
    this.stopping = false;
    this.lastSequence = -1;
    this.nextSequence = 0;
    this.stdoutBuffer = "";
    this.state = initialState;
    this.approvalMessageIds.clear();
    this.shutdownPromise = null;
    this.shutdownRequestId = null;
    this.shutdownAcked = false;
    this.ackWaiters = [];
    this.exitWaiters = [];
    this.detachChild();

    try {
      const command =
        this.options.backendCommand ??
        process.env.HASHCODE_BACKEND_COMMAND ??
        DEFAULT_BACKEND_COMMAND;
      const args =
        this.options.backendArgs !== undefined
          ? [...this.options.backendArgs, ...this.sessionArguments]
          : [...DEFAULT_BACKEND_ARGS, ...this.sessionArguments];
      const child = spawn(command, args, {
        stdio: ["pipe", "pipe", "pipe"],
        cwd: resolveBackendWorkingDirectory(this.options.cwd),
        env: {
          ...process.env,
          FORCE_COLOR: "0",
          ...this.options.env,
        },
        windowsHide: true,
      });
      this.process = child;

      child.stdout?.setEncoding("utf8");
      child.stderr?.setEncoding("utf8");

      const onStdoutData = (chunk: string | Buffer) => {
        this.onStdout(chunk.toString());
      };
      const onStdoutEnd = () => {
        this.flushStdoutRemainder();
        this.onStatusChange?.("backend stdout closed");
      };
      const onStderrData = (chunk: string | Buffer) => {
        this.onStderr?.(chunk.toString());
      };
      const onChildError = (error: Error) => {
        this.onError?.(error);
        this.connecting = false;
      };
      const onChildExit = (code: number | null, signal: NodeJS.Signals | null) => {
        const detail =
          code !== null
            ? `code ${code}`
            : signal !== null
              ? `signal ${signal}`
              : "unknown reason";
        this.onStatusChange?.(`backend exited (${detail})`);
        if (!this.stopping && code !== 0) {
          this.onError?.(new Error(`backend exited with ${detail}`));
        }
        this.connecting = false;
      };
      const onChildClose = () => {
        if (this.stdoutBuffer.trim().length > 0) {
          this.flushStdoutRemainder();
        }
        if (this.process === child) this.process = null;
        this.connecting = false;
        this.stopping = false;
        if (this.childCleanup === cleanup) this.childCleanup = null;
        cleanup();
        this.resolveExitWaiters();
        this.notifyAckWaiters();
      };
      const cleanup = () => {
        child.stdout?.off("data", onStdoutData);
        child.stdout?.off("end", onStdoutEnd);
        child.stderr?.off("data", onStderrData);
        child.off("error", onChildError);
        child.off("exit", onChildExit);
        child.off("close", onChildClose);
      };
      this.childCleanup = cleanup;

      child.stdout?.on("data", onStdoutData);
      child.stdout?.on("end", onStdoutEnd);
      child.stderr?.on("data", onStderrData);
      child.on("error", onChildError);
      child.on("exit", onChildExit);
      child.on("close", onChildClose);

      this.onStatusChange?.("backend started");
    } catch (error) {
      this.onError?.(toError(error));
      this.connecting = false;
      this.process = null;
    }
  }

  private detachChild(): void {
    const cleanup = this.childCleanup;
    this.childCleanup = null;
    cleanup?.();
  }

  private notifyAckWaiters(): void {
    const waiters = this.ackWaiters;
    this.ackWaiters = [];
    for (const waiter of waiters) waiter();
  }

  private resolveExitWaiters(): void {
    const waiters = this.exitWaiters;
    this.exitWaiters = [];
    for (const waiter of waiters) waiter();
  }

  private waitForShutdownAck(timeoutMs: number): Promise<boolean> {
    if (this.shutdownAcked) return Promise.resolve(true);
    if (this.process === null) return Promise.resolve(false);

    return new Promise((resolve) => {
      let settled = false;
      let timer: ReturnType<typeof setTimeout> | undefined;
      let waiter: () => void = () => {};
      const finish = () => {
        if (settled) return;
        settled = true;
        if (timer !== undefined) clearTimeout(timer);
        this.ackWaiters = this.ackWaiters.filter((item) => item !== waiter);
        resolve(this.shutdownAcked);
      };
      waiter = () => finish();
      this.ackWaiters.push(waiter);
      timer = setTimeout(finish, Math.max(0, timeoutMs));
    });
  }

  private waitForExit(timeoutMs: number): Promise<boolean> {
    if (this.process === null) return Promise.resolve(true);

    return new Promise((resolve) => {
      let settled = false;
      let timer: ReturnType<typeof setTimeout> | undefined;
      let waiter: () => void = () => {};
      const finish = (exited: boolean) => {
        if (settled) return;
        settled = true;
        if (timer !== undefined) clearTimeout(timer);
        this.exitWaiters = this.exitWaiters.filter((item) => item !== waiter);
        resolve(exited || this.process === null);
      };
      waiter = () => finish(true);
      this.exitWaiters.push(waiter);
      timer = setTimeout(
        () => finish(this.process === null),
        Math.max(0, timeoutMs),
      );
    });
  }

  private onStdout(chunk: string): void {
    this.stdoutBuffer += chunk;
    this.processCompleteLines();
  }

  private processCompleteLines(): void {
    let newlineIndex = this.stdoutBuffer.indexOf("\n");
    while (newlineIndex !== -1) {
      const line = this.stdoutBuffer.slice(0, newlineIndex).trim();
      this.stdoutBuffer = this.stdoutBuffer.slice(newlineIndex + 1);
      if (line.length > 0) this.processLine(line);
      newlineIndex = this.stdoutBuffer.indexOf("\n");
    }
  }

  private flushStdoutRemainder(): void {
    const remainder = this.stdoutBuffer.trim();
    this.stdoutBuffer = "";
    if (remainder.length > 0) this.processLine(remainder);
  }

  private processLine(line: string): void {
    const envelope = decodeBackendEventLine(line, {
      lastSequence: this.lastSequence,
    });
    if (!envelope) {
      this.onError?.(
        new Error(
          `invalid or out-of-order backend protocol frame (last sequence ${this.lastSequence})`,
        ),
      );
      return;
    }

    // decodeBackendEventLine validates the payload, but validate again to keep
    // the narrowing explicit for TypeScript and any future decoder changes.
    const validation = validateBackendEvent(envelope.payload);
    if (!validation.ok) {
      this.onError?.(new Error(validation.error));
      return;
    }

    this.lastSequence = envelope.sequence;
    const event = validation.value;
    if (event.type === "approval_required") {
      this.approvalMessageIds.set(event.id, envelope.messageId);
    } else if (event.type === "approval_resolved") {
      this.approvalMessageIds.delete(event.id);
    }
    if (
      event.type === "shutdown_ack" &&
      this.shutdownRequestId !== null &&
      envelope.correlationId === this.shutdownRequestId
    ) {
      this.shutdownAcked = true;
      this.notifyAckWaiters();
    }
    this.state = applyEvent(this.state, envelope.sequence, event);
    this.onEvent?.(event);
  }

  private writeCommand(payload: FrontendCommand, correlationId?: string): string {
    const stdin = this.process?.stdin;
    if (!stdin || stdin.destroyed || !stdin.writable) {
      throw new Error("backend is not connected");
    }
    const sequence = this.nextSequence;
    const messageId = `frontend-${sequence}-${payload.type}`;
    const line = encodeFrontendCommand(
      sequence,
      payload,
      correlationId === undefined
        ? { messageId }
        : { messageId, correlationId },
    );
    stdin.write(line, "utf8");
    this.nextSequence += 1;
    return messageId;
  }

  async sendMessage(text: string): Promise<void> {
    this.writeCommand({ type: "send_message", text });
  }

  async sendApprovalResponse(
    approvalId: string,
    choice: "once" | "session" | "reject",
    confirmation?: string,
    reason?: string,
  ): Promise<void> {
    const correlationId = this.approvalMessageIds.get(approvalId);
    if (!correlationId) {
      throw new Error(`unknown approval request '${approvalId}'`);
    }
    this.writeCommand(
      {
        type: "approval_response",
        id: approvalId,
        choice,
        ...(confirmation === undefined ? {} : { confirmation }),
        ...(reason === undefined ? {} : { reason }),
      },
      correlationId,
    );
  }

  async sendCancel(reason?: string): Promise<void> {
    this.writeCommand({
      type: "cancel",
      ...(reason === undefined ? {} : { reason }),
    });
  }

  async sendCommand(name: string, argument = ""): Promise<void> {
    this.writeCommand({
      type: "command",
      name,
      ...(argument.length > 0 ? { argument } : {}),
    });
  }

  async sendListSessions(): Promise<void> {
    this.writeCommand({ type: "list_sessions" });
  }

  async sendNewSession(): Promise<void> {
    await this.restartForSession(["--new-session"]);
  }

  async sendResumeSession(sessionId: string): Promise<void> {
    await this.restartForSession(["--session", sessionId]);
  }

  async sendDeleteSession(sessionId: string): Promise<void> {
    this.writeCommand({ type: "delete_session", sessionId });
  }

  private async restartForSession(argumentsForSession: string[]): Promise<void> {
    if (isAgentBusyStatus(this.state.status)) {
      const error = new Error("Cannot switch sessions while a task is active.");
      this.onError?.(error);
      throw error;
    }
    if (this.sessionSwitchPromise !== null) {
      await this.sessionSwitchPromise;
      return;
    }
    const switchPromise = (async () => {
      await this.shutdown("session switch");
      this.sessionArguments = argumentsForSession;
      await this.start();
      await this.sendListSessions();
    })();
    this.sessionSwitchPromise = switchPromise;
    try {
      await switchPromise;
    } finally {
      if (this.sessionSwitchPromise === switchPromise) {
        this.sessionSwitchPromise = null;
      }
    }
  }

  private writeShutdownCommand(reason?: string): string {
    return this.writeCommand({
      type: "shutdown",
      ...(reason === undefined ? {} : { reason }),
    });
  }

  async sendShutdown(reason?: string): Promise<void> {
    try {
      this.writeShutdownCommand(reason);
    } catch (error) {
      this.onError?.(toError(error));
    }
  }

  shutdown(reason?: string): Promise<void> {
    if (this.shutdownPromise === null) {
      this.shutdownPromise = this.performShutdown(reason);
    }
    return this.shutdownPromise;
  }

  private async performShutdown(reason?: string): Promise<void> {
    const child = this.process;
    if (child === null) return;
    this.stopping = true;

    let requestId: string | null = null;
    const stdin = child.stdin;
    if (stdin && !stdin.destroyed && stdin.writable) {
      try {
        requestId = this.writeShutdownCommand(reason);
      } catch (error) {
        this.onError?.(toError(error));
      }
    }

    if (requestId !== null) {
      this.shutdownRequestId = requestId;
      try {
        stdin?.end();
      } catch {
        // Stdin may already be closed if the backend exited first.
      }
      const deadline = Date.now() + this.shutdownTimeoutMs;
      const acked = await this.waitForShutdownAck(this.shutdownTimeoutMs);
      if (this.process === null) return;
      if (!acked) {
        await this.forceTerminate(child);
        return;
      }
      const remaining = Math.max(0, deadline - Date.now());
      const exited = await this.waitForExit(remaining);
      if (!exited) await this.forceTerminate(child);
      return;
    }

    const exited = await this.waitForExit(this.shutdownTimeoutMs);
    if (!exited) await this.forceTerminate(child);
  }

  private async forceTerminate(child: ChildProcess): Promise<void> {
    if (this.process !== child) return;
    if (child.exitCode === null && child.signalCode === null) {
      try {
        child.kill("SIGKILL");
      } catch {
        try {
          child.kill();
        } catch {
          // Process may already be gone.
        }
      }
    }
    const exited = await this.waitForExit(FORCE_KILL_TIMEOUT_MS);
    if (exited) return;

    // Last-resort cleanup if the platform never reports close.
    if (this.process === child) this.process = null;
    this.connecting = false;
    this.stopping = false;
    this.detachChild();
    child.stdin?.destroy();
    child.stdout?.destroy();
    child.stderr?.destroy();
    this.resolveExitWaiters();
    this.notifyAckWaiters();
  }

  getState(): AppState {
    return this.state;
  }

  stop(): void {
    if (this.shutdownPromise !== null) return;
    this.stopping = true;
    const child = this.process;
    this.detachChild();
    child?.stdin?.destroy();
    child?.stdout?.destroy();
    child?.stderr?.destroy();
    if (child && child.exitCode === null && child.signalCode === null) {
      try {
        child.kill();
      } catch {
        // Process may already be gone.
      }
    }
    this.process = null;
    this.connecting = false;
    this.stopping = false;
    this.stdoutBuffer = "";
    this.resolveExitWaiters();
    this.notifyAckWaiters();
  }
}

function toError(value: unknown): Error {
  return value instanceof Error ? value : new Error(String(value));
}
