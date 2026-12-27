/**
 * Pure keyboard/validation/layout helpers for the message composer.
 *
 * Keeping these decisions independent of OpenTUI renderables makes the
 * composer's key semantics and responsive sizing straightforward to unit test.
 */

export type ComposerKeyLike = {
  name: string;
  ctrl?: boolean;
  meta?: boolean;
  shift?: boolean;
  option?: boolean;
  super?: boolean;
  hyper?: boolean;
  repeated?: boolean;
};

export type ComposerAvailability = {
  busy?: boolean;
  disabled?: boolean;
};

export type ComposerKeyContext = ComposerAvailability & {
  draft: string;
};

export type ComposerKeyAction =
  | { type: "command_palette" }
  | { type: "cancel" }
  | { type: "newline" }
  | { type: "submit"; text: string }
  | { type: "blocked"; reason: "busy" | "disabled" }
  | { type: "ignore" };

export type ComposerSubmissionResult =
  | { ok: true; text: string }
  | { ok: false; reason: "blank" | "busy" | "disabled" };

const ENTER_KEY_NAMES = new Set(["return", "enter", "kpenter"]);
const ESCAPE_KEY_NAMES = new Set(["escape", "esc"]);

export function isPlainModifierFree(key: ComposerKeyLike): boolean {
  return (
    !key.ctrl &&
    !key.meta &&
    !key.shift &&
    !key.option &&
    !key.super &&
    !key.hyper
  );
}

export function isEnterKey(key: ComposerKeyLike): boolean {
  return ENTER_KEY_NAMES.has(key.name);
}

export function isCommandPaletteKey(key: ComposerKeyLike): boolean {
  return (
    key.name === "p" &&
    Boolean(key.ctrl) &&
    !key.meta &&
    !key.shift &&
    !key.option &&
    !key.super &&
    !key.hyper
  );
}

export function isEscapeKey(key: ComposerKeyLike): boolean {
  return ESCAPE_KEY_NAMES.has(key.name) && isPlainModifierFree(key);
}

export function validateComposerSubmission(
  draft: string,
  availability: ComposerAvailability = {},
): ComposerSubmissionResult {
  if (availability.disabled) {
    return { ok: false, reason: "disabled" };
  }
  if (availability.busy) {
    return { ok: false, reason: "busy" };
  }
  const text = draft.trim();
  if (text.length === 0) {
    return { ok: false, reason: "blank" };
  }
  return { ok: true, text };
}

/**
 * Map a keydown event to a composer action.
 *
 * Returns `null` when the key is not composer-specific and should be handled by
 * the native textarea (typing, arrows, backspace, paste, Ctrl+C, etc.).
 */
export function resolveComposerKey(
  key: ComposerKeyLike,
  context: ComposerKeyContext,
): ComposerKeyAction | null {
  if (isCommandPaletteKey(key)) {
    return { type: "command_palette" };
  }
  if (isEscapeKey(key)) {
    return { type: "cancel" };
  }
  if (key.name === "linefeed") {
    return { type: "newline" };
  }
  if (isEnterKey(key)) {
    if (!isPlainModifierFree(key)) {
      return { type: "newline" };
    }
    const result = validateComposerSubmission(context.draft, context);
    if (result.ok) return { type: "submit", text: result.text };
    if (result.reason === "blank") return { type: "ignore" };
    return { type: "blocked", reason: result.reason };
  }
  return null;
}

/**
 * Estimate how many visual rows the draft needs in a textarea of `width`
 * display cells. The component clamps this to its bounded row limit.
 */
export function estimateComposerRows(text: string, width: number): number {
  const limit = Math.max(1, Math.floor(width));
  const lines = text.split(/\r\n|\r|\n/);
  let rows = 0;
  for (const line of lines) {
    rows += countWrappedLineRows(line, limit);
  }
  return Math.max(1, rows);
}

function countWrappedLineRows(line: string, limit: number): number {
  if (line.length === 0) return 1;
  let rows = 1;
  let column = 0;
  const tokens = line.match(/\S+/g) ?? [];

  for (const token of tokens) {
    const wordLength = Array.from(token).length;
    if (column > 0) {
      if (column + 1 + wordLength <= limit) {
        column += 1 + wordLength;
        continue;
      }
      rows += 1;
      column = 0;
    }
    if (wordLength <= limit) {
      column = wordLength;
      continue;
    }
    let remaining = wordLength;
    while (remaining > 0) {
      const available = limit - column;
      if (available <= 0) {
        rows += 1;
        column = 0;
        continue;
      }
      const take = Math.min(available, remaining);
      column += take;
      remaining -= take;
      if (remaining > 0) {
        rows += 1;
        column = 0;
      }
    }
  }
  return rows;
}

export function getComposerInnerWidth(
  layoutWidth: number,
  horizontalPadding: number,
): number {
  return Math.max(1, Math.floor(layoutWidth) - horizontalPadding * 2 - 4);
}

export function resolveComposerMaxRows(
  height: number,
  compact: boolean,
  requestedMaxRows = 6,
): number {
  const configured = Math.max(1, Math.floor(requestedMaxRows));
  const compactLimit = compact ? Math.min(configured, 3) : configured;
  const heightLimit = Math.max(1, Math.floor(Math.max(0, height) / 4));
  return Math.max(1, Math.min(configured, compactLimit, heightLimit));
}

export function resolveComposerHeight(
  draft: string,
  innerWidth: number,
  maxRows: number,
): number {
  const boundedMax = Math.max(1, Math.floor(maxRows));
  return Math.min(boundedMax, Math.max(1, estimateComposerRows(draft, innerWidth)));
}

export function composerHint(innerWidth: number): string {
  if (innerWidth >= 68) {
    return "Enter send · Shift+Enter newline · Ctrl+P commands · Esc clear/cancel";
  }
  if (innerWidth >= 38) {
    return "Enter send · Shift+Enter newline · Esc";
  }
  if (innerWidth >= 28) {
    return "Enter send · Shift+Enter newline";
  }
  return "Enter send";
}

export function composerBlockedNotice(
  availability: ComposerAvailability,
): string | null {
  if (availability.disabled && availability.busy) {
    return "Not connected and agent busy — draft preserved; submit paused";
  }
  if (availability.disabled) {
    return "Not connected — draft preserved; submit paused";
  }
  if (availability.busy) {
    return "Agent busy — draft preserved; submit paused";
  }
  return null;
}
