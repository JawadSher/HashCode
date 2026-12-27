import {
  createContext,
  useContext,
  useMemo,
  type ReactNode,
} from "react";
import {
  DEFAULT_THEME_NAME,
  THEME_NAMES,
  getTheme,
  resolveAvailableThemes,
  resolveThemeName,
} from "./registry";
import type { ThemeDefinition, ThemeTokens } from "./tokens";

export type ThemeContextValue = {
  /** Canonical registered theme name. */
  readonly name: string;
  readonly definition: ThemeDefinition;
  readonly tokens: ThemeTokens;
  readonly availableThemes: readonly string[];
};

export function createThemeContextValue(
  themeName?: unknown,
  availableThemes?: readonly string[],
): ThemeContextValue {
  const name = resolveThemeName(themeName);
  const definition = getTheme(name);
  const resolvedAvailable = resolveAvailableThemes(
    availableThemes && availableThemes.length > 0
      ? availableThemes
      : THEME_NAMES,
    [name],
  );
  return {
    name,
    definition,
    tokens: definition.tokens,
    availableThemes: resolvedAvailable,
  };
}

const fallbackTheme = createThemeContextValue(DEFAULT_THEME_NAME);
const ThemeContext = createContext<ThemeContextValue>(fallbackTheme);

export type ThemeProviderProps = {
  theme?: unknown;
  availableThemes?: readonly string[];
  children: ReactNode;
};

export function ThemeProvider({
  theme,
  availableThemes,
  children,
}: ThemeProviderProps) {
  const value = useMemo(
    () => createThemeContextValue(theme, availableThemes),
    [theme, availableThemes],
  );
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  return useContext(ThemeContext);
}

export { ThemeContext };
