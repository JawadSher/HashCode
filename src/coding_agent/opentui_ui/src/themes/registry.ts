import {
  THEME_TOKEN_KEYS,
  type ThemeDefinition,
  type ThemeTokens,
} from "./tokens";

/**
 * Built-in OpenTUI palettes. Names match the backend theme manager where
 * practical (`opencode`, `monochrome`, `tokyo-night`, `catppuccin-mocha`,
 * `dracula`, `nord`), with explicit `dark` and `light` themes in addition.
 */
export const DEFAULT_THEME_NAME = "opencode";

export const THEME_REGISTRY: Readonly<Record<string, ThemeDefinition>> = {
  opencode: {
    name: "opencode",
    description:
      "Near-black background, dark gray panels, light text, and a consistent blue accent for focus and active states.",
    appearance: "dark",
    tokens: {
      background: "#0A0A0A",
      panel: "#202020",
      panelBorder: "#292929",
      text: "#F5F5F5",
      primary: "#F5F5F5",
      secondary: "#A3A3A3",
      muted: "#858585",
      accent: "#568BFF",
      accentSecondary: "#858585",
      border: "#292929",
      success: "#3FB950",
      warning: "#D29922",
      error: "#F85149",
      info: "#568BFF",
      tool: "#568BFF",
      approval: "#D29922",
      diffAdd: "#3FB950",
      diffRemove: "#F85149",
      user: "#F5F5F5",
      assistant: "#F5F5F5",
      selection: "#213B63",
      focus: "#568BFF",
    },
  },
  dark: {
    name: "dark",
    description:
      "Neutral high-contrast dark palette for terminals without a color preference.",
    appearance: "dark",
    tokens: {
      background: "#111111",
      panel: "#1C1C1C",
      panelBorder: "#333333",
      text: "#E6E6E6",
      primary: "#FFFFFF",
      secondary: "#B4B4B4",
      muted: "#7A7A7A",
      accent: "#60A5FA",
      accentSecondary: "#94A3B8",
      border: "#3A3A3A",
      success: "#4ADE80",
      warning: "#FBBF24",
      error: "#F87171",
      info: "#38BDF8",
      tool: "#7DD3FC",
      approval: "#FBBF24",
      diffAdd: "#4ADE80",
      diffRemove: "#F87171",
      user: "#F8FAFC",
      assistant: "#E2E8F0",
      selection: "#1E3A5F",
      focus: "#60A5FA",
    },
  },
  light: {
    name: "light",
    description:
      "Light background with dark text and accessible blue, green, amber, and red status accents.",
    appearance: "light",
    tokens: {
      background: "#FFFFFF",
      panel: "#F4F4F5",
      panelBorder: "#D4D4D8",
      text: "#18181B",
      primary: "#09090B",
      secondary: "#52525B",
      muted: "#71717A",
      accent: "#2563EB",
      accentSecondary: "#64748B",
      border: "#D4D4D8",
      success: "#15803D",
      warning: "#B45309",
      error: "#DC2626",
      info: "#0369A1",
      tool: "#0369A1",
      approval: "#B45309",
      diffAdd: "#15803D",
      diffRemove: "#DC2626",
      user: "#1D4ED8",
      assistant: "#18181B",
      selection: "#DBEAFE",
      focus: "#2563EB",
    },
  },
  monochrome: {
    name: "monochrome",
    description: "Restrained grayscale palette with no chromatic accents.",
    appearance: "dark",
    tokens: {
      background: "#0A0A0A",
      panel: "#1A1A1A",
      panelBorder: "#404040",
      text: "#F5F5F5",
      primary: "#FFFFFF",
      secondary: "#D4D4D4",
      muted: "#8A8A8A",
      accent: "#FFFFFF",
      accentSecondary: "#D4D4D4",
      border: "#404040",
      success: "#F5F5F5",
      warning: "#D4D4D4",
      error: "#F5F5F5",
      info: "#D4D4D4",
      tool: "#D4D4D4",
      approval: "#F5F5F5",
      diffAdd: "#F5F5F5",
      diffRemove: "#B0B0B0",
      user: "#F5F5F5",
      assistant: "#F5F5F5",
      selection: "#3F3F46",
      focus: "#FFFFFF",
    },
  },
  "tokyo-night": {
    name: "tokyo-night",
    description: "Cool blue and violet accents on a deep navy background.",
    appearance: "dark",
    tokens: {
      background: "#1A1B26",
      panel: "#24283B",
      panelBorder: "#3B4261",
      text: "#C0CAF5",
      primary: "#C0CAF5",
      secondary: "#A9B1D6",
      muted: "#565F89",
      accent: "#7AA2F7",
      accentSecondary: "#BB9AF7",
      border: "#3B4261",
      success: "#9ECE6A",
      warning: "#E0AF68",
      error: "#F7768E",
      info: "#7AA2F7",
      tool: "#7DCFFF",
      approval: "#E0AF68",
      diffAdd: "#9ECE6A",
      diffRemove: "#F7768E",
      user: "#BB9AF7",
      assistant: "#C0CAF5",
      selection: "#2F3B66",
      focus: "#7AA2F7",
    },
  },
  "catppuccin-mocha": {
    name: "catppuccin-mocha",
    description: "Soft pastel accents on a muted dark palette.",
    appearance: "dark",
    tokens: {
      background: "#1E1E2E",
      panel: "#181825",
      panelBorder: "#585B70",
      text: "#CDD6F4",
      primary: "#CDD6F4",
      secondary: "#BAC2DE",
      muted: "#6C7086",
      accent: "#89B4FA",
      accentSecondary: "#CBA6F7",
      border: "#585B70",
      success: "#A6E3A1",
      warning: "#F9E2AF",
      error: "#F38BA8",
      info: "#89B4FA",
      tool: "#89DCEB",
      approval: "#F9E2AF",
      diffAdd: "#A6E3A1",
      diffRemove: "#F38BA8",
      user: "#CBA6F7",
      assistant: "#CDD6F4",
      selection: "#313244",
      focus: "#89B4FA",
    },
  },
  dracula: {
    name: "dracula",
    description: "High contrast purple and pink accents on charcoal.",
    appearance: "dark",
    tokens: {
      background: "#282A36",
      panel: "#21222C",
      panelBorder: "#6272A4",
      text: "#F8F8F2",
      primary: "#F8F8F2",
      secondary: "#E2E2DC",
      muted: "#6272A4",
      accent: "#BD93F9",
      accentSecondary: "#FF79C6",
      border: "#6272A4",
      success: "#50FA7B",
      warning: "#F1FA8C",
      error: "#FF5555",
      info: "#8BE9FD",
      tool: "#8BE9FD",
      approval: "#FFB86C",
      diffAdd: "#50FA7B",
      diffRemove: "#FF5555",
      user: "#FF79C6",
      assistant: "#F8F8F2",
      selection: "#44475A",
      focus: "#BD93F9",
    },
  },
  nord: {
    name: "nord",
    description: "Muted arctic blue and teal accents on a slate background.",
    appearance: "dark",
    tokens: {
      background: "#2E3440",
      panel: "#3B4252",
      panelBorder: "#4C566A",
      text: "#ECEFF4",
      primary: "#ECEFF4",
      secondary: "#D8DEE9",
      muted: "#7B88A1",
      accent: "#88C0D0",
      accentSecondary: "#81A1C1",
      border: "#4C566A",
      success: "#A3BE8C",
      warning: "#EBCB8B",
      error: "#BF616A",
      info: "#81A1C1",
      tool: "#8FBCBB",
      approval: "#EBCB8B",
      diffAdd: "#A3BE8C",
      diffRemove: "#BF616A",
      user: "#88C0D0",
      assistant: "#ECEFF4",
      selection: "#434C5E",
      focus: "#88C0D0",
    },
  },
};

/** Backend aliases that map onto a concrete frontend palette. */
export const THEME_ALIASES: Readonly<Record<string, string>> = {
  default: DEFAULT_THEME_NAME,
  "opencode-dark": "opencode",
};

export const THEME_NAMES: readonly string[] = Object.keys(THEME_REGISTRY);

function canonicalize(input: string): string {
  return input.trim().toLowerCase().replace(/[\s_]+/g, "-");
}

/**
 * Return the canonical registered theme name for a backend-provided value, or
 * `undefined` when the value is unknown/blank.
 */
export function findThemeName(name: unknown): string | undefined {
  if (typeof name !== "string") return undefined;
  const normalized = canonicalize(name);
  if (!normalized) return undefined;
  const aliased = THEME_ALIASES[normalized] ?? normalized;
  return Object.prototype.hasOwnProperty.call(THEME_REGISTRY, aliased)
    ? aliased
    : undefined;
}

/** Resolve a theme name, falling back safely to the default theme. */
export function resolveThemeName(name: unknown): string {
  return findThemeName(name) ?? DEFAULT_THEME_NAME;
}

/** Look up a theme definition with default fallback for unknown names. */
export function getTheme(name: unknown): ThemeDefinition {
  return THEME_REGISTRY[resolveThemeName(name)];
}

/** Resolve a usable token palette for any backend-supplied theme name. */
export function getThemeTokens(name: unknown): ThemeTokens {
  return getTheme(name).tokens;
}

/**
 * Map a backend-provided theme list to known, unique canonical theme names.
 * Unknown entries are omitted; an empty result falls back to `fallback` (or
 * the default theme when no fallback is available).
 */
export function resolveAvailableThemes(
  names: readonly string[] | undefined,
  fallback: readonly string[] = [DEFAULT_THEME_NAME],
): string[] {
  const resolved: string[] = [];
  for (const name of names ?? []) {
    const canonical = findThemeName(name);
    if (canonical && !resolved.includes(canonical)) resolved.push(canonical);
  }
  if (resolved.length > 0) return resolved;
  const safeFallback = (fallback ?? [])
    .map((name) => findThemeName(name))
    .filter((name): name is string => name !== undefined);
  return safeFallback.length > 0 ? [...new Set(safeFallback)] : [DEFAULT_THEME_NAME];
}

/** Compile-time guard used by tests to ensure every token key is declared. */
export function hasCompleteTokens(tokens: Record<string, string>): tokens is Record<
  (typeof THEME_TOKEN_KEYS)[number],
  string
> {
  return THEME_TOKEN_KEYS.every(
    (key) => typeof tokens[key] === "string" && tokens[key].trim().length > 0,
  );
}
