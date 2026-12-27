/** Safe, bounded display formatting helpers shared by status/activity surfaces. */

export function normalizeSingleLine(value: string): string {
  return value
    .replace(/[\u0000-\u001f\u007f]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * Normalize arbitrary display text to one bounded line. Never returns more
 * than `maxChars` code points; truncation is marked with an ellipsis.
 */
export function truncateDisplayText(value: string, maxChars: number): string {
  const normalized = normalizeSingleLine(value);
  const limit = Math.max(1, Math.floor(maxChars));
  const chars = Array.from(normalized);
  if (chars.length <= limit) return normalized;
  if (limit === 1) return "…";
  return `${chars.slice(0, limit - 1).join("")}…`;
}

export function formatDuration(durationMs: number | undefined): string | null {
  if (
    durationMs === undefined ||
    !Number.isFinite(durationMs) ||
    durationMs < 0
  ) {
    return null;
  }
  const rounded = Math.round(durationMs);
  if (rounded < 1000) return `${rounded}ms`;
  if (rounded < 60_000) {
    const seconds = rounded / 1000;
    return `${seconds < 10 ? seconds.toFixed(1) : Math.round(seconds)}s`;
  }
  const totalSeconds = Math.round(rounded / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return seconds === 0 ? `${minutes}m` : `${minutes}m ${seconds}s`;
}
