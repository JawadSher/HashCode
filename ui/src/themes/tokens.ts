/**
 * Semantic theme tokens for the OpenTUI frontend.
 *
 * Components must reference these tokens through the theme context/registry
 * instead of embedding palette literals. Theme definitions in `registry.ts` are
 * the only frontend files that own concrete color values.
 */

export const THEME_TOKEN_KEYS = [
  "background",
  "panel",
  "panelBorder",
  "text",
  "primary",
  "secondary",
  "muted",
  "accent",
  "accentSecondary",
  "border",
  "success",
  "warning",
  "error",
  "info",
  "tool",
  "approval",
  "diffAdd",
  "diffRemove",
  "user",
  "assistant",
  "selection",
  "focus",
] as const;

export type ThemeTokenKey = (typeof THEME_TOKEN_KEYS)[number];

/** Complete semantic palette shared by every registered theme. */
export type ThemeTokens = Readonly<Record<ThemeTokenKey, string>>;

export type ThemeAppearance = "dark" | "light";

export type ThemeDefinition = {
  readonly name: string;
  readonly description: string;
  readonly appearance: ThemeAppearance;
  readonly tokens: ThemeTokens;
};
