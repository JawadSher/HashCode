// TASK-016: Frontend transport client with JSONL framing and process lifecycle.
// Launches the Python backend child process, parses JSONL stdout with partial
// frame handling, validates messages, writes sequenced frontend commands, and
// correlates approval responses back to the backend envelope that requested
// them.

import { spawn, type ChildProcess } from "node:child_process";
import {
  decodeBackendEventLine,
  encodeFrontendCommand,
  validateBackendEvent,
  type BackendEvent,
  type FrontendCommand,
} from "./protocol";
import { applyEvent, initialState, type AppState } from "./state";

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
  private lastSequence = -1;
  private nextSequence = 0;
  private stdoutBuffer = "";
  private connecting = false;
  private stopping = false;
  private state: AppState = initialState;
  /** Maps backend approval payload ids to their protocol message ids. */
  private readonly approvalMessageIds = new Map<string, string>();

  constructor(options: TransportOptions = {}) {
    this.options = options;
    this.onEvent = options.onEvent ?? null;
    this.onStatusChange = options.onStatusChange ?? null;
    this.onError = options.onError ?? null;
    this.onStderr = options.onStderr ?? null;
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

    try {
      const command =
        this.options.backendCommand ??
        process.env.HASHCODE_BACKEND_COMMAND ??
        DEFAULT_BACKEND_COMMAND;
      const args =
        this.options.backendArgs !== undefined
          ? [...this.options.backendArgs]
          : [...DEFAULT_BACKEND_ARGS];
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
      child.stdout?.on("data", (chunk: string | Buffer) => {
        this.onStdout(chunk.toString());
      });
      child.stdout?.on("end", () => {
        this.flushStdoutRemainder();
        this.onStatusChange?.("backend stdout closed");
      });
      child.stderr?.on("data", (chunk: string | Buffer) => {
        this.onStderr?.(chunk.toString());
      });
      child.on("error", (error) => {
        this.onError?.(error);
        this.connecting = false;
      });
      child.on("exit", (code, signal) => {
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
        this.process = null;
        this.connecting = false;
        this.stopping = false;
      });

      this.onStatusChange?.("backend started");
    } catch (error) {
      this.onError?.(toError(error));
      this.connecting = false;
      this.process = null;
    }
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
    this.writeCommand({ type: "new_session" });
  }

  async sendResumeSession(sessionId: string): Promise<void> {
    this.writeCommand({ type: "resume_session", sessionId });
  }

  async sendDeleteSession(sessionId: string): Promise<void> {
    this.writeCommand({ type: "delete_session", sessionId });
  }

  async sendShutdown(reason?: string): Promise<void> {
    try {
      this.writeCommand({
        type: "shutdown",
        ...(reason === undefined ? {} : { reason }),
      });
    } catch (error) {
      this.onError?.(toError(error));
    }
  }

  async shutdown(): Promise<void> {
    this.stopping = true;
    await this.sendShutdown();
    this.process?.stdin?.end();
    this.process?.kill();
  }

  getState(): AppState {
    return this.state;
  }

  stop(): void {
    this.stopping = true;
    this.process?.stdin?.destroy();
    this.process?.kill();
    this.process = null;
    this.connecting = false;
    this.stdoutBuffer = "";
  }
}

function toError(value: unknown): Error {
  return value instanceof Error ? value : new Error(String(value));
}
