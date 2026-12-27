/**
 * HashCode OpenTUI JSONL protocol, version 1.
 *
 * Transport contract
 * ------------------
 * - The Python backend writes `BackendEvent` envelopes to its dedicated
 *   protocol stdout and the frontend writes `FrontendCommand` envelopes to the
 *   backend's stdin. Each frame is exactly one newline-terminated JSON object.
 * - stdout is reserved for protocol frames; diagnostics belong on stderr and
 *   `events.jsonl` remains an independent audit log.
 *
 * Envelope
 * --------
 * `{ version: 1, sequence, messageId, correlationId?, payload }`
 * - `sequence`: non-negative safe integer, strictly increasing within a
 *   writer's stream (validated against `lastSequence` where provided).
 * - `messageId`: non-empty stable identifier unique within a process pair.
 * - `correlationId`: non-empty id of the message this frame answers. Required
 *   for frontend `approval_response` (references the `approval_required`
 *   envelope `messageId`) and for backend response events `command_result`,
 *   `session_list`, `session_deleted`, and `shutdown_ack` (references the
 *   requesting command's `messageId`). Optional elsewhere.
 * - `payload`: discriminated by `type`; validated strictly at runtime below.
 *
 * This file is the authoritative TypeScript schema; TASK-010 must mirror the
 * same envelope and payload rules in Python.
 */

export const PROTOCOL_VERSION = 1 as const;
export type ProtocolVersion = typeof PROTOCOL_VERSION;

export type ApprovalChoice = "once" | "session" | "reject";
export type ApprovalResolutionStatus = "approved" | "rejected" | "cancelled";
export type AgentStatus =
  | "idle"
  | "thinking"
  | "responding"
  | "tool"
  | "approval"
  | "error"
  | "cancelled";
export type ToolOutcome = "completed" | "failed" | "denied" | "blocked" | "cancelled";
export type DeletionChallengeKind = "file" | "folder" | "project";

export type DeletionChallenge = {
  kind: DeletionChallengeKind;
  /** Exact text the user must enter in the approval UI (e.g. "yes", "DELETE", "DELETE <project>"). */
  expectedText: string;
  prompt?: string;
};

export type SessionInfo = {
  id: string;
  active?: boolean;
  cwd?: string;
  title?: string;
  updatedAt?: string;
  messageCount?: number;
};

export type BackendEvent =
  | {
      type: "hello";
      sessionId: string;
      cwd: string;
      model: string;
      provider: string;
      mode: string;
      theme?: string;
      themes?: string[];
    }
  | { type: "user_message"; id: string; text: string }
  | { type: "assistant_start"; id: string }
  | { type: "assistant_delta"; id: string; text: string }
  | { type: "assistant_end"; id: string }
  | { type: "tool_start"; id: string; name: string; summary: string; target?: string }
  | { type: "tool_update"; id: string; summary: string }
  | {
      type: "tool_end";
      id: string;
      summary: string;
      success: boolean;
      outcome?: ToolOutcome;
    }
  | {
      type: "approval_required";
      id: string;
      prompt: string;
      choices: ApprovalChoice[];
      stage?: string;
      tool?: string;
      target?: string;
      reason?: string;
      preview?: string;
      diff?: string;
      deletionChallenge?: DeletionChallenge;
    }
  | {
      type: "approval_resolved";
      id: string;
      choice: ApprovalChoice;
      status: ApprovalResolutionStatus;
      message?: string;
    }
  | { type: "status"; status: AgentStatus; detail?: string }
  | { type: "session_updated"; sessionId: string }
  | { type: "session_list"; sessions: SessionInfo[] }
  | { type: "session_deleted"; sessionId: string; message?: string }
  | { type: "theme_updated"; theme: string; themes?: string[] }
  | {
      type: "command_result";
      name: string;
      success: boolean;
      output?: string;
      error?: string;
      exit?: boolean;
      clear?: boolean;
    }
  | { type: "error"; message: string; code?: string; detail?: string }
  | { type: "cancelled"; reason?: string }
  | {
      type: "final_report";
      id: string;
      summary: string;
      details?: string;
      success: boolean;
    }
  | { type: "shutdown_ack"; reason?: string };

export type FrontendCommand =
  | { type: "send_message"; text: string }
  | {
      type: "approval_response";
      id: string;
      choice: ApprovalChoice;
      confirmation?: string;
      reason?: string;
    }
  | { type: "cancel"; reason?: string }
  | { type: "command"; name: string; argument?: string }
  | { type: "list_sessions" }
  | { type: "new_session" }
  | { type: "resume_session"; sessionId: string }
  | { type: "delete_session"; sessionId: string }
  | { type: "shutdown"; reason?: string };

export type ProtocolPayload = BackendEvent | FrontendCommand;
export type ProtocolDirection = "backend" | "frontend";

export type Envelope<T = ProtocolPayload> = {
  version: ProtocolVersion;
  sequence: number;
  messageId: string;
  correlationId?: string;
  payload: T;
};

export type ValidationResult<T> =
  | { ok: true; value: T }
  | { ok: false; error: string; issues: string[] };

export type ValidateEnvelopeOptions = {
  direction?: ProtocolDirection;
  /** If provided, `sequence` must be strictly greater than this value. */
  lastSequence?: number;
};

export type EncodeOptions = {
  /**
   * Stable unique message id. If omitted, a deterministic fallback based on
   * sequence and payload type is used (tests/simple callers); production
   * writers should supply their own globally unique ids.
   */
  messageId?: string;
  correlationId?: string;
};

export class ProtocolValidationError extends Error {
  readonly issues: string[];

  constructor(message: string, issues: string[] = [message]) {
    super(message);
    this.name = "ProtocolValidationError";
    this.issues = issues;
  }
}

const BACKEND_EVENT_TYPES = [
  "hello",
  "user_message",
  "assistant_start",
  "assistant_delta",
  "assistant_end",
  "tool_start",
  "tool_update",
  "tool_end",
  "approval_required",
  "approval_resolved",
  "status",
  "session_updated",
  "session_list",
  "session_deleted",
  "theme_updated",
  "command_result",
  "error",
  "cancelled",
  "final_report",
  "shutdown_ack",
] as const satisfies readonly BackendEvent["type"][];

const FRONTEND_COMMAND_TYPES = [
  "send_message",
  "approval_response",
  "cancel",
  "command",
  "list_sessions",
  "new_session",
  "resume_session",
  "delete_session",
  "shutdown",
] as const satisfies readonly FrontendCommand["type"][];

const BACKEND_EVENT_TYPE_SET: ReadonlySet<string> = new Set(BACKEND_EVENT_TYPES);
const FRONTEND_COMMAND_TYPE_SET: ReadonlySet<string> = new Set(FRONTEND_COMMAND_TYPES);

const REQUIRED_RESPONSE_CORRELATION: Record<ProtocolDirection, ReadonlySet<string>> = {
  frontend: new Set(["approval_response"]),
  backend: new Set(["command_result", "session_list", "session_deleted", "shutdown_ack"]),
};

const APPROVAL_CHOICES: readonly ApprovalChoice[] = ["once", "session", "reject"];
const APPROVAL_RESOLUTION_STATUSES: readonly ApprovalResolutionStatus[] = [
  "approved",
  "rejected",
  "cancelled",
];
const AGENT_STATUSES: readonly AgentStatus[] = [
  "idle",
  "thinking",
  "responding",
  "tool",
  "approval",
  "error",
  "cancelled",
];
const TOOL_OUTCOMES: readonly ToolOutcome[] = [
  "completed",
  "failed",
  "denied",
  "blocked",
  "cancelled",
];
const DELETION_CHALLENGE_KINDS: readonly DeletionChallengeKind[] = ["file", "folder", "project"];

const COMMAND_NAME_PATTERN = /^[a-z][a-z0-9_-]*$/;

export function isBackendEventType(value: unknown): value is BackendEvent["type"] {
  return typeof value === "string" && BACKEND_EVENT_TYPE_SET.has(value);
}

export function isFrontendCommandType(value: unknown): value is FrontendCommand["type"] {
  return typeof value === "string" && FRONTEND_COMMAND_TYPE_SET.has(value);
}

type RecordLike = Record<string, unknown>;

class SchemaError extends Error {}

function ok<T>(value: T): ValidationResult<T> {
  return { ok: true, value };
}

function fail<T>(issues: string | string[]): ValidationResult<T> {
  const list = Array.isArray(issues) ? issues : [issues];
  return { ok: false, error: list.join("; "), issues: list };
}

function isRecord(value: unknown): value is RecordLike {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function assertSchema(condition: unknown, message: string): asserts condition {
  if (!condition) throw new SchemaError(message);
}

function asObject(value: unknown, path: string): RecordLike {
  assertSchema(isRecord(value), `${path} must be an object`);
  return value;
}

function requiredString(
  object: RecordLike,
  key: string,
  options: { allowEmpty?: boolean } = {},
): string {
  const value = object[key];
  assertSchema(typeof value === "string", `${key} must be a string`);
  if (!options.allowEmpty) {
    assertSchema(value.trim().length > 0, `${key} must be a non-empty string`);
  }
  return value;
}

function optionalString(object: RecordLike, key: string): string | undefined {
  const value = object[key];
  if (value === undefined) return undefined;
  assertSchema(typeof value === "string", `${key} must be a string when present`);
  return value;
}

function optionalNonEmptyString(object: RecordLike, key: string): string | undefined {
  const value = object[key];
  if (value === undefined) return undefined;
  assertSchema(
    typeof value === "string" && value.trim().length > 0,
    `${key} must be a non-empty string when present`,
  );
  return value;
}

function requiredBoolean(object: RecordLike, key: string): boolean {
  const value = object[key];
  assertSchema(typeof value === "boolean", `${key} must be a boolean`);
  return value;
}

function optionalBoolean(object: RecordLike, key: string): boolean | undefined {
  const value = object[key];
  if (value === undefined) return undefined;
  assertSchema(typeof value === "boolean", `${key} must be a boolean when present`);
  return value;
}

function optionalNonNegativeInteger(object: RecordLike, key: string): number | undefined {
  const value = object[key];
  if (value === undefined) return undefined;
  assertSchema(
    typeof value === "number" && Number.isSafeInteger(value) && value >= 0,
    `${key} must be a non-negative safe integer when present`,
  );
  return value;
}

function requiredEnum<T extends string>(
  object: RecordLike,
  key: string,
  values: readonly T[],
): T {
  const value = object[key];
  assertSchema(typeof value === "string", `${key} must be a string`);
  assertSchema(
    (values as readonly string[]).includes(value),
    `${key} must be one of: ${values.join(", ")}`,
  );
  return value as T;
}

function optionalEnum<T extends string>(
  object: RecordLike,
  key: string,
  values: readonly T[],
): T | undefined {
  if (object[key] === undefined) return undefined;
  return requiredEnum(object, key, values);
}

function nonEmptyStringArray(value: unknown, path: string, allowEmpty: boolean): string[] {
  assertSchema(Array.isArray(value), `${path} must be an array`);
  if (!allowEmpty) {
    assertSchema(value.length > 0, `${path} must not be empty`);
  }
  value.forEach((item, index) => {
    assertSchema(
      typeof item === "string" && item.trim().length > 0,
      `${path}[${index}] must be a non-empty string`,
    );
  });
  return value as string[];
}

function validateSessionInfo(value: unknown, path: string): SessionInfo {
  const object = asObject(value, path);
  requiredString(object, "id");
  optionalBoolean(object, "active");
  optionalString(object, "cwd");
  optionalString(object, "title");
  optionalString(object, "updatedAt");
  optionalNonNegativeInteger(object, "messageCount");
  return value as SessionInfo;
}

function validateDeletionChallenge(value: unknown, path: string): DeletionChallenge {
  const object = asObject(value, path);
  requiredEnum(object, "kind", DELETION_CHALLENGE_KINDS);
  requiredString(object, "expectedText");
  optionalString(object, "prompt");
  return value as DeletionChallenge;
}

function validateChoices(value: unknown): ApprovalChoice[] {
  assertSchema(Array.isArray(value), "choices must be an array");
  assertSchema(value.length > 0, "choices must not be empty");
  value.forEach((item, index) => {
    assertSchema(
      typeof item === "string" && (APPROVAL_CHOICES as readonly string[]).includes(item),
      `choices[${index}] must be one of: ${APPROVAL_CHOICES.join(", ")}`,
    );
  });
  return value as ApprovalChoice[];
}

function validateCommandName(object: RecordLike, key = "name"): string {
  const name = requiredString(object, key);
  assertSchema(COMMAND_NAME_PATTERN.test(name), `${key} must match ${COMMAND_NAME_PATTERN}`);
  return name;
}

function assertOnlyBackendFieldsAreValid(type: BackendEvent["type"], object: RecordLike): void {
  switch (type) {
    case "hello":
      requiredString(object, "sessionId");
      requiredString(object, "cwd");
      requiredString(object, "model");
      requiredString(object, "provider");
      requiredString(object, "mode");
      optionalNonEmptyString(object, "theme");
      if (object.themes !== undefined) nonEmptyStringArray(object.themes, "themes", false);
      break;
    case "user_message":
      requiredString(object, "id");
      requiredString(object, "text");
      break;
    case "assistant_start":
    case "assistant_end":
      requiredString(object, "id");
      break;
    case "assistant_delta":
      requiredString(object, "id");
      requiredString(object, "text", { allowEmpty: true });
      break;
    case "tool_start":
      requiredString(object, "id");
      requiredString(object, "name");
      requiredString(object, "summary");
      optionalString(object, "target");
      break;
    case "tool_update":
      requiredString(object, "id");
      requiredString(object, "summary");
      break;
    case "tool_end":
      requiredString(object, "id");
      requiredString(object, "summary");
      requiredBoolean(object, "success");
      optionalEnum(object, "outcome", TOOL_OUTCOMES);
      break;
    case "approval_required":
      requiredString(object, "id");
      requiredString(object, "prompt");
      validateChoices(object.choices);
      optionalString(object, "stage");
      optionalString(object, "tool");
      optionalString(object, "target");
      optionalString(object, "reason");
      optionalString(object, "preview");
      optionalString(object, "diff");
      if (object.deletionChallenge !== undefined) {
        validateDeletionChallenge(object.deletionChallenge, "deletionChallenge");
      }
      break;
    case "approval_resolved":
      requiredString(object, "id");
      requiredEnum(object, "choice", APPROVAL_CHOICES);
      requiredEnum(object, "status", APPROVAL_RESOLUTION_STATUSES);
      optionalString(object, "message");
      break;
    case "status":
      requiredEnum(object, "status", AGENT_STATUSES);
      optionalString(object, "detail");
      break;
    case "session_updated":
      requiredString(object, "sessionId");
      break;
    case "session_list":
      assertSchema(Array.isArray(object.sessions), "sessions must be an array");
      object.sessions.forEach((session, index) => {
        validateSessionInfo(session, `sessions[${index}]`);
      });
      break;
    case "session_deleted":
      requiredString(object, "sessionId");
      optionalString(object, "message");
      break;
    case "theme_updated":
      requiredString(object, "theme");
      if (object.themes !== undefined) nonEmptyStringArray(object.themes, "themes", false);
      break;
    case "command_result":
      validateCommandName(object);
      requiredBoolean(object, "success");
      optionalString(object, "output");
      optionalString(object, "error");
      optionalBoolean(object, "exit");
      optionalBoolean(object, "clear");
      break;
    case "error":
      requiredString(object, "message");
      optionalString(object, "code");
      optionalString(object, "detail");
      break;
    case "cancelled":
      optionalString(object, "reason");
      break;
    case "final_report":
      requiredString(object, "id");
      requiredString(object, "summary");
      optionalString(object, "details");
      requiredBoolean(object, "success");
      break;
    case "shutdown_ack":
      optionalString(object, "reason");
      break;
  }
}

function assertOnlyFrontendFieldsAreValid(type: FrontendCommand["type"], object: RecordLike): void {
  switch (type) {
    case "send_message":
      requiredString(object, "text");
      break;
    case "approval_response":
      requiredString(object, "id");
      requiredEnum(object, "choice", APPROVAL_CHOICES);
      optionalString(object, "confirmation");
      optionalString(object, "reason");
      break;
    case "cancel":
      optionalString(object, "reason");
      break;
    case "command":
      validateCommandName(object);
      optionalString(object, "argument");
      break;
    case "list_sessions":
    case "new_session":
      break;
    case "resume_session":
    case "delete_session":
      requiredString(object, "sessionId");
      break;
    case "shutdown":
      optionalString(object, "reason");
      break;
  }
}

export function validateBackendEvent(value: unknown): ValidationResult<BackendEvent> {
  try {
    const object = asObject(value, "payload");
    const type = requiredString(object, "type");
    if (!isBackendEventType(type)) return fail(`unknown backend event type '${type}'`);
    assertOnlyBackendFieldsAreValid(type, object);
    return ok(value as BackendEvent);
  } catch (error) {
    if (error instanceof SchemaError) return fail(error.message);
    throw error;
  }
}

export function validateFrontendCommand(value: unknown): ValidationResult<FrontendCommand> {
  try {
    const object = asObject(value, "payload");
    const type = requiredString(object, "type");
    if (!isFrontendCommandType(type)) return fail(`unknown frontend command type '${type}'`);
    assertOnlyFrontendFieldsAreValid(type, object);
    return ok(value as FrontendCommand);
  } catch (error) {
    if (error instanceof SchemaError) return fail(error.message);
    throw error;
  }
}

export function validatePayload(
  value: unknown,
  direction?: ProtocolDirection,
): ValidationResult<ProtocolPayload> {
  if (direction === "backend") return validateBackendEvent(value);
  if (direction === "frontend") return validateFrontendCommand(value);
  if (!isRecord(value) || typeof value.type !== "string") {
    return fail("payload must be an object with a string type");
  }
  if (isBackendEventType(value.type)) return validateBackendEvent(value);
  if (isFrontendCommandType(value.type)) return validateFrontendCommand(value);
  return fail(`unknown payload type '${value.type}'`);
}

export function validateSequence(
  sequence: unknown,
  lastSequence?: number,
): ValidationResult<number> {
  if (typeof sequence !== "number" || !Number.isSafeInteger(sequence) || sequence < 0) {
    return fail("sequence must be a non-negative safe integer");
  }
  if (lastSequence !== undefined && sequence <= lastSequence) {
    return fail("sequence must be strictly greater than the previous sequence");
  }
  return ok(sequence);
}

export function validateEnvelope(
  value: unknown,
  options: ValidateEnvelopeOptions = {},
): ValidationResult<Envelope<ProtocolPayload>> {
  try {
    const object = asObject(value, "envelope");
    assertSchema(
      object.version === PROTOCOL_VERSION,
      `unsupported protocol version (expected ${PROTOCOL_VERSION})`,
    );
    const sequence = validateSequence(object.sequence, options.lastSequence);
    if (!sequence.ok) return sequence;
    const messageId = requiredString(object, "messageId");
    const correlationId = optionalNonEmptyString(object, "correlationId");
    assertSchema(object.payload !== undefined, "payload is required");

    const payloadResult = validatePayload(object.payload, options.direction);
    if (!payloadResult.ok) return payloadResult;
    const payload = payloadResult.value;
    const direction: ProtocolDirection =
      options.direction ?? (isBackendEventType(payload.type) ? "backend" : "frontend");
    if (REQUIRED_RESPONSE_CORRELATION[direction].has(payload.type)) {
      assertSchema(
        correlationId !== undefined,
        `correlationId is required for ${direction} ${payload.type}`,
      );
    }

    const envelope: Envelope<ProtocolPayload> = {
      version: PROTOCOL_VERSION,
      sequence: sequence.value,
      messageId,
      ...(correlationId !== undefined ? { correlationId } : {}),
      payload,
    };
    return ok(envelope);
  } catch (error) {
    if (error instanceof SchemaError) return fail(error.message);
    throw error;
  }
}

export function parseProtocolLine<T = ProtocolPayload>(
  line: string,
  options: ValidateEnvelopeOptions = {},
): ValidationResult<Envelope<T>> {
  if (typeof line !== "string") return fail("line must be a string");
  const text = line.trim();
  if (!text) return fail("empty protocol line");
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return fail("malformed JSON");
  }
  const result = validateEnvelope(raw, options);
  if (!result.ok) return result;
  return { ok: true, value: result.value as Envelope<T> };
}

/** Non-throwing single-line decoder; returns `undefined` for any invalid frame. */
export function decodeLine<T = ProtocolPayload>(
  line: string,
  options: ValidateEnvelopeOptions = {},
): Envelope<T> | undefined {
  const result = parseProtocolLine<T>(line, options);
  return result.ok ? result.value : undefined;
}

export function decodeBackendEventLine(
  line: string,
  options: Omit<ValidateEnvelopeOptions, "direction"> = {},
): Envelope<BackendEvent> | undefined {
  return decodeLine<BackendEvent>(line, { ...options, direction: "backend" });
}

export function decodeFrontendCommandLine(
  line: string,
  options: Omit<ValidateEnvelopeOptions, "direction"> = {},
): Envelope<FrontendCommand> | undefined {
  return decodeLine<FrontendCommand>(line, { ...options, direction: "frontend" });
}

/**
 * Encode one validated protocol frame as a single newline-terminated JSONL
 * line. JSON.stringify escapes newlines inside string fields; no raw CR/LF is
 * emitted inside the frame. Throws `ProtocolValidationError` for invalid input.
 */
export function encodeLine(
  sequence: number,
  payload: ProtocolPayload,
  options: EncodeOptions = {},
): string {
  const payloadType = isRecord(payload) && typeof payload.type === "string" ? payload.type : "unknown";
  let direction: ProtocolDirection;
  if (isBackendEventType(payloadType)) {
    direction = "backend";
  } else if (isFrontendCommandType(payloadType)) {
    direction = "frontend";
  } else {
    const validation = validatePayload(payload);
    if (!validation.ok) throw new ProtocolValidationError(validation.error, validation.issues);
    throw new ProtocolValidationError("unknown payload type");
  }

  const messageId = options.messageId ?? `msg-${String(sequence)}-${payloadType}`;
  const envelope: Record<string, unknown> = {
    version: PROTOCOL_VERSION,
    sequence,
    messageId,
    ...(options.correlationId !== undefined ? { correlationId: options.correlationId } : {}),
    payload,
  };
  const result = validateEnvelope(envelope, { direction });
  if (!result.ok) throw new ProtocolValidationError(result.error, result.issues);
  return `${JSON.stringify(result.value)}\n`;
}

export function encodeBackendEvent(
  sequence: number,
  payload: BackendEvent,
  options: EncodeOptions = {},
): string {
  return encodeLine(sequence, payload, options);
}

export function encodeFrontendCommand(
  sequence: number,
  payload: FrontendCommand,
  options: EncodeOptions = {},
): string {
  return encodeLine(sequence, payload, options);
}
