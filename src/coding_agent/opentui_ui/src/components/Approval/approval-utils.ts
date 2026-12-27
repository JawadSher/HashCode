/**
 * Pure validation/keyboard helpers for the approval panel.
 *
 * The typed deletion rules mirror `src/coding_agent/permissions/approval.py`
 * exactly, but the backend always re-validates: the UI gate is a convenience,
 * never the authority.
 *
 * - `delete_file`   -> yes/no confirmation (`yes` case-insensitive)
 * - `delete_folder` -> exact `DELETE`
 * - `delete_project`-> exact `DELETE <project name>`
 */

import type {
  ApprovalChoice,
  DeletionChallenge,
} from "../../protocol";

export const APPROVAL_CHOICES: readonly ApprovalChoice[] = [
  "once",
  "session",
  "reject",
];

/** The safe highlighted choice when nothing is destructive. */
export const DEFAULT_APPROVAL_CHOICE: ApprovalChoice = "reject";

export type ApprovalKeyLike = {
  name: string;
  ctrl?: boolean;
  meta?: boolean;
  shift?: boolean;
  option?: boolean;
  super?: boolean;
  hyper?: boolean;
  repeated?: boolean;
};

export type ApprovalKeyAction =
  | { type: "previous_choice" }
  | { type: "next_choice" }
  | { type: "submit"; choice: ApprovalChoice }
  | { type: "reject" }
  | { type: "ignore" };

const ENTER_KEY_NAMES = new Set(["return", "enter", "kpenter"]);
const ESCAPE_KEY_NAMES = new Set(["escape", "esc"]);
const PREVIOUS_KEY_NAMES = new Set(["up", "left"]);
const NEXT_KEY_NAMES = new Set(["down", "right", "tab"]);

function isPlain(key: ApprovalKeyLike): boolean {
  return (
    !key.ctrl &&
    !key.meta &&
    !key.shift &&
    !key.option &&
    !key.super &&
    !key.hyper
  );
}

/**
 * Whether this approval request is a typed deletion challenge.
 * Mirrors Python `_DELETE_STAGES` plus the challenge payload presence.
 */
export function isDeletionApproval(
  request: { stage?: string; deletionChallenge?: DeletionChallenge },
): boolean {
  return (
    request.deletionChallenge !== undefined ||
    request.stage === "delete_file" ||
    request.stage === "delete_folder" ||
    request.stage === "delete_project"
  );
}

/** Words Python's `ApprovalManager` accepts for file-deletion yes/no. */
const FILE_APPROVE_WORDS = new Set(["y", "yes", "approve", "approved"]);

/**
 * Validate typed confirmation text against the exact challenge.
 * Returns true only when the text matches what Python requires.
 */
export function validateDeletionConfirmation(
  confirmation: string,
  challenge: DeletionChallenge,
): boolean {
  const answer = confirmation.trim();
  if (challenge.kind === "file") {
    return FILE_APPROVE_WORDS.has(answer.toLowerCase());
  }
  // folder and project require the exact expected text (case-sensitive).
  return answer === challenge.expectedText;
}

/**
 * The exact confirmation the UI should forward for the given choice.
 * `reject` never carries a confirmation; invalid text is never sent.
 */
export function confirmationForChoice(
  choice: ApprovalChoice,
  confirmation: string,
  challenge: DeletionChallenge | undefined,
): string | undefined {
  if (choice === "reject") return undefined;
  if (challenge === undefined) return undefined;
  return validateDeletionConfirmation(confirmation, challenge)
    ? confirmation
    : undefined;
}

export type ApprovalResponse = {
  id: string;
  choice: ApprovalChoice;
  confirmation?: string;
};

/** Build the callback payload only after UI challenge validation passes. */
export function approvalResponse(
  request: { id: string; deletionChallenge?: DeletionChallenge },
  choice: ApprovalChoice,
  confirmation: string,
): ApprovalResponse | null {
  if (choice === "reject") {
    return { id: request.id, choice };
  }
  if (request.deletionChallenge !== undefined) {
    if (!validateDeletionConfirmation(confirmation, request.deletionChallenge)) {
      return null;
    }
    return { id: request.id, choice, confirmation };
  }
  return { id: request.id, choice };
}

/** Offered choices for a request, always including a reject escape hatch. */
export function offeredChoices(
  choices: readonly ApprovalChoice[],
): ApprovalChoice[] {
  const offered: ApprovalChoice[] = [];
  for (const choice of APPROVAL_CHOICES) {
    if (choices.includes(choice)) offered.push(choice);
  }
  if (!offered.includes("reject")) offered.push("reject");
  return offered;
}

export type ApprovalKeyContext = {
  offered: readonly ApprovalChoice[];
  selectedIndex: number;
  /** Submit is invalid (e.g. typed confirmation mismatch). */
  submitDisabled: boolean;
  /** Resolved requests can never be answered again. */
  resolved: boolean;
};

/**
 * Map a keydown to an approval action. Only plain (modifier-free) keys are
 * approval-owned; anything else falls through to the app (`null`).
 */
export function resolveApprovalKey(
  key: ApprovalKeyLike,
  context: ApprovalKeyContext,
): ApprovalKeyAction | null {
  if (context.resolved) {
    if (isPlain(key) && ESCAPE_KEY_NAMES.has(key.name)) {
      return { type: "reject" };
    }
    return null;
  }
  if (!isPlain(key)) return null;
  if (ENTER_KEY_NAMES.has(key.name)) {
    if (context.submitDisabled) return { type: "ignore" };
    const choice = context.offered[context.selectedIndex];
    if (choice === undefined) return { type: "reject" };
    return { type: "submit", choice };
  }
  if (ESCAPE_KEY_NAMES.has(key.name)) {
    return { type: "reject" };
  }
  if (PREVIOUS_KEY_NAMES.has(key.name)) {
    return { type: "previous_choice" };
  }
  if (NEXT_KEY_NAMES.has(key.name)) {
    return { type: "next_choice" };
  }
  return null;
}

export function nextChoiceIndex(
  offered: readonly ApprovalChoice[],
  current: number,
  delta: 1 | -1,
): number {
  if (offered.length === 0) return 0;
  const bounded = Math.max(0, Math.min(offered.length - 1, current));
  return (bounded + delta + offered.length) % offered.length;
}

/** Stable UI label for each approval choice. */
export function approvalChoiceLabel(choice: ApprovalChoice): string {
  switch (choice) {
    case "once":
      return "Allow once";
    case "session":
      return "Allow for session";
    default:
      return "Reject";
  }
}

export function riskFromStage(stage: string | undefined): "danger" | "action" {
  return stage !== undefined && stage.startsWith("delete")
    ? "danger"
    : "action";
}

/** Hint line describing the exact typed requirement, when present. */
export function deletionChallengeHint(
  challenge: DeletionChallenge | undefined,
): string | null {
  if (challenge === undefined) return null;
  if (challenge.kind === "file") {
    return 'Type "yes" to confirm deleting this file';
  }
  if (challenge.kind === "folder") {
    return 'Type "DELETE" to confirm deleting this folder and its contents';
  }
  return `Type "${challenge.expectedText}" to confirm deleting the entire project`;
}
