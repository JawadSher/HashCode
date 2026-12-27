/** Pure responsive layout decisions for the OpenTUI application shell. */

export const COMPACT_WIDTH = 56;
export const COMPACT_HEIGHT = 18;
export const SESSION_MIN_WIDTH = 80;
export const WELCOME_CONTEXT_MIN_WIDTH = 32;

export type TerminalSize = {
  width: number;
  height: number;
};

export type ResponsiveLayout = {
  width: number;
  height: number;
  narrow: boolean;
  short: boolean;
  compact: boolean;
  horizontalPadding: number;
  headerPaddingTop: number;
  showHeaderSubtitle: boolean;
  showHeaderMetadata: boolean;
  showHeaderSession: boolean;
  showWelcomeContext: boolean;
  showWelcomeHints: boolean;
  shellRegionsMinHeight: number;
};

function normalizeDimension(value: number): number {
  return Number.isFinite(value) ? Math.max(0, Math.floor(value)) : 0;
}

export function resolveResponsiveLayout(
  width: number,
  height: number,
): ResponsiveLayout {
  const safeWidth = normalizeDimension(width);
  const safeHeight = normalizeDimension(height);
  const narrow = safeWidth < COMPACT_WIDTH;
  const short = safeHeight < COMPACT_HEIGHT;
  const compact = narrow || short;

  return {
    width: safeWidth,
    height: safeHeight,
    narrow,
    short,
    compact,
    horizontalPadding: narrow ? 1 : 2,
    headerPaddingTop: compact ? 0 : 1,
    showHeaderSubtitle: !narrow,
    showHeaderMetadata: !compact,
    showHeaderSession: !compact && safeWidth >= SESSION_MIN_WIDTH,
    showWelcomeContext: !short && safeWidth >= WELCOME_CONTEXT_MIN_WIDTH,
    showWelcomeHints: !compact,
    shellRegionsMinHeight: compact ? 4 : 6,
  };
}
