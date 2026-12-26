// TASK-016: Frontend transport client with JSONL framing and process lifecycle
// Launches/connects to the Python backend child process, parses JSONL stdout,
// validates messages, writes sequenced frontend commands, and manages lifecycle.

import { BackendEvent, AppState, initialState, applyEvent } from './state';
import { PROTOCOL_VERSION, validateBackendEvent, validateSequence } from './protocol';
import { spawn, ChildProcess, ChildProcessExitCode, EventEmitter } from 'child_process';
import type { readableStreamFromReadable } from 'stream';

const BACKEND_PATH = new URL('.').pathname + '../../hashcode'; // relative to ui/
const STDIN_PIPE = 'pipe';
const STDOUT_PIPE = 'pipe';
const STDERR_PIPE = 'pipe';

interface TransportOptions {
  onEvent?: (event: BackendEvent) => void;
  onStatusChange?: (status: string) => void;
  onError?: (error: Error) => void;
}

export type { BackendEvent, AppState };

export class TransportClient {
  private process: ChildProcess | null = null;
  private stdoutStream: NodeJS.ReadableStream | null = null;
  private stdinStream: NodeJS.WritableStream | null = null;
  private readonly onEvent: ((event: BackendEvent) => void) | null;
  private readonly onStatusChange: ((status: string) => void) | null;
  private readonly onError: ((error: Error) => void) | null;
  private lastSequence = -1;
  private stdoutBuffer = '';
  private connecting = false;

  constructor(options: TransportOptions) {
    this.onEvent = options.onEvent ?? null;
    this.onStatusChange = onStatusChange ?? null;
    this.onError = onError ?? null;
  }

  async start(): Promise<void> {
    if (this.connecting || this.process !== null) return;
    this.connecting = true;

    try {
      this.process = spawn(BACKEND_PATH, [], {
        stdio: [STDIN_PIPE, STDOUT_PIPE, STDERR_PIPE],
        env: { ...process.env, FORCE_COLOR: '0' },
        windowsHideConsole: false,
      });

      this.stdoutStream = this.process.stdout as NodeJS.ReadableStream;
      this.stdinStream = this.process.stdin as NodeJS.WritableStream;

      this.process.on('error', (err) => {
        this.onError?.(err);
        this.connecting = false;
      });

      this.process.on('exit', (code) => {
        this.onStatusChange?.(process exited with code );
        this.connecting = false;
        this.process = null;
        this.stdoutStream = null;
        this.stdinStream = null;
      });

      this.process.on('close', () => {
        this.connecting = false;
        this.process = null;
        this.stdoutStream = null;
        this.stdinStream = null;
      });

      // Start reading stdout
      this.readStdoutLoop();

      this.onStatusChange?.('backend started');
    } catch (err) {
      this.onError?.(err as Error);
      this.connecting = false;
    }
  }

  private readStdoutLoop(): void {
    if (!this.stdoutStream) return;

    this.stdoutStream.on('data', (chunk: Buffer) => {
      const chunkStr = chunk.toString();
      this.stdoutBuffer += chunkStr;
      this.processMessages();

      // Continue reading as long as there's data
      if (!this.stdoutStream.destroyed) {
        // The stream will emit 'data' events as long as data is available
      }
    });

    this.stdoutStream.on('end', () => {
      this.onStatusChange?.('backend stdout closed');
      this.process?.kill();
    });
  }

  private processMessages(): void {
    while (this.stdoutBuffer.length > 0) {
      const newlineIdx = this.stdoutBuffer.indexOf('\n');
      if (newlineIdx === -1) break; // incomplete line, wait for more data

      const line = this.stdoutBuffer.substring(0, newlineIdx).trim();
      this.stdoutBuffer = this.stdoutBuffer.substring(newlineIdx + 1);

      if (!line) continue; // skip empty lines

      try {
        const parsed = JSON.parse(line);
        if (!parsed.version || parsed.version !== PROTOCOL_VERSION) {
          this.onError?.(new Error(invalid protocol version: ));
          continue;
        }

        // Validate sequence
        const seqValidation = validateSequence(parsed.sequence, this.lastSequence);
        if (seqValidation instanceof Error) {
          this.onError?.seqValidation;
          continue;
        }
        this.lastSequence = parsed.sequence;

        // Validate the backend event
        const validation = validateBackendEvent(parsed.payload);
        if (validation instanceof Error) {
          this.onError?.(validation);
          continue;
        }

        const event: BackendEvent = validation.payload;
        this.lastSequence = event.id ? this.lastSequence : this.lastSequence; // use event id tracking if needed
        this.onEvent?.(event);
      } catch (e) {
        this.onError?.(e instanceof Error ? e : new Error(ailed to parse JSONL line: ));
      }
    }
  }

  async sendMessage(text: string): Promise<void> {
    if (!this.stdinStream) throw new Error('backend not connected');
    const command: FrontendCommand = {
      type: 'send_message',
      payload: { text },
    };
    this.stdinStream.write(JSON.stringify(command) + '\n');
  }

  async sendApprovalResponse(approvalId: string, choice: 'once' | 'session' | 'reject', confirmation?: string, reason?: string): Promise<void> {
    if (!this.stdinStream) throw new Error('backend not connected');
    const command: FrontendCommand = {
      type: 'approval_response',
      payload: { id: approvalId, choice, confirmation, reason },
    };
    this.stdinStream.write(JSON.stringify(command) + '\n');
  }

  async sendCancel(reason?: string): Promise<void> {
    if (!this.stdinStream) throw new Error('backend not connected');
    const command: FrontendCommand = {
      type: 'cancel',
      payload: { reason },
    };
    this.stdinStream.write(JSON.stringify(command) + '\n');
  }

  async sendCommand(name: string, argument: string = ''): Promise<void> {
    if (!this.stdinStream) throw new Error('backend not connected');
    const command: FrontendCommand = {
      type: 'command',
      payload: { name, argument },
    };
    this.stdinStream.write(JSON.stringify(command) + '\n');
  }

  async sendListSessions(): Promise<void> {
    if (!this.stdinStream) throw new Error('backend not connected');
    const command: FrontendCommand = {
      type: 'list_sessions',
      payload: {},
    };
    this.stdinStream.write(JSON.stringify(command) + '\n');
  }

  async sendNewSession(): Promise<void> {
    if (!this.stdinStream) throw new Error('backend not connected');
    const command: FrontendCommand = {
      type: 'new_session',
      payload: {},
    };
    this.stdinStream.write(JSON.stringify(command) + '\n');
  }

  async sendResumeSession(sessionId: string): Promise<void> {
    if (!this.stdinStream) throw new Error('backend not connected');
    const command: FrontendCommand = {
      type: 'resume_session',
      payload: { sessionId },
    };
    this.stdinStream.write(JSON.stringify(command) + '\n');
  }

  async sendDeleteSession(sessionId: string): Promise<void> {
    if (!this.stdinStream) throw new Error('backend not connected');
    const command: FrontendCommand = {
      type: 'delete_session',
      payload: { sessionId },
    };
    this.stdinStream.write(JSON.stringify(command) + '\n');
  }

  async sendShutdown(reason?: string): Promise<void> {
    if (!this.stdinStream) throw new Error('backend not connected');
    const command: FrontendCommand = {
      type: 'shutdown',
      payload: { reason },
    };
    this.stdinStream.write(JSON.stringify(command) + '\n');
    // Don't close stdin immediately - let the backend acknowledge with shutdown_ack
  }

  async shutdown(): Promise<void> {
    await this.sendShutdown();
    if (this.stdinStream) {
      this.stdinStream.end();
    }
    this.process?.kill();
  }

  getState(): AppState {
    return {
      messages: [], // messages are tracked via onEvent
      status: 'idle',
      detail: 'Not connected',
      sessionId: '',
      cwd: '',
      model: '',
      provider: '',
      mode: 'build',
      lastSequence: this.lastSequence,
    };
  }

  stop(): void {
    if (this.process) {
      this.process.kill();
      this.process = null;
    }
    if (this.stdoutStream) {
      this.stdoutStream.destroy();
      this.stdoutStream = null;
    }
    if (this.stdinStream) {
      this.stdinStream.destroy();
      this.stdinStream = null;
    }
  }
}
