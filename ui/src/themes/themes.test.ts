import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { applyEvent, initialState } from "../state";
import { createThemeContextValue } from "./context";
import {
  DEFAULT_THEME_NAME,
  THEME_NAMES,
  THEME_REGISTRY,
  findThemeName,
  getTheme,
  getThemeTokens,
  hasCompleteTokens,
  resolveAvailableThemes,
  resolveThemeName,
} from "./registry";
import { THEME_TOKEN_KEYS } from "./tokens";

const REQUIRED_THEME_NAMES = [
  "opencode",
  "monochrome",
  "tokyo-night",
  "catppuccin-mocha",
  "dracula",
  "nord",
  "dark",
  "light",
];

function relativeLuminance(hex: string): number {
  const channels = [1, 3, 5].map((offset) => {
    const value = Number.parseInt(hex.slice(offset, offset + 2), 16) / 255;
    return value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}

function contrastRatio(a: string, b: string): number {
  const lumA = relativeLuminance(a);
  const lumB = relativeLuminance(b);
  const lighter = Math.max(lumA, lumB);
  const darker = Math.min(lumA, lumB);
  return (lighter + 0.05) / (darker + 0.05);
}

function collectTsxFiles(directory: string): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const fullPath = join(directory, entry.name);
    if (entry.isDirectory()) return collectTsxFiles(fullPath);
    return entry.isFile() && entry.name.endsWith(".tsx") ? [fullPath] : [];
  });
}

describe("theme token set", () => {
  it("defines every semantic token for every registered theme", () => {
    expect(THEME_NAMES).toEqual(expect.arrayContaining(REQUIRED_THEME_NAMES));

    for (const name of THEME_NAMES) {
      const definition = THEME_REGISTRY[name];
      expect(definition.name).toBe(name);
      expect(definition.description.trim().length).toBeGreaterThan(0);
      expect(["dark", "light"]).toContain(definition.appearance);
      expect(Object.keys(definition.tokens).sort()).toEqual(
        [...THEME_TOKEN_KEYS].sort(),
      );
      expect(hasCompleteTokens(definition.tokens)).toBe(true);

      for (const token of THEME_TOKEN_KEYS) {
        expect(definition.tokens[token]).toMatch(/^#[0-9A-Fa-f]{6}$/);
      }
    }
  });

  it("includes readable dark and light palettes with semantic status colors", () => {
    const dark = getTheme("dark");
    const light = getTheme("light");
    expect(dark.appearance).toBe("dark");
    expect(light.appearance).toBe("light");
    expect(dark.tokens.background).not.toBe(light.tokens.background);

    for (const name of ["opencode", "dark", "light", "nord", "dracula"]) {
      const tokens = getThemeTokens(name);
      expect(contrastRatio(tokens.text, tokens.background)).toBeGreaterThanOrEqual(
        4.5,
      );
      expect(
        contrastRatio(tokens.primary, tokens.background),
      ).toBeGreaterThanOrEqual(4.5);
    }
  });
});

describe("theme registry and fallback", () => {
  it("resolves backend theme names, aliases, and normalized variants", () => {
    expect(resolveThemeName("opencode")).toBe("opencode");
    expect(resolveThemeName("tokyo-night")).toBe("tokyo-night");
    expect(resolveThemeName("  Tokyo_Night  ")).toBe("tokyo-night");
    expect(resolveThemeName("DEFAULT")).toBe(DEFAULT_THEME_NAME);
    expect(findThemeName("catppuccin-mocha")).toBe("catppuccin-mocha");
    expect(findThemeName("not-a-theme")).toBeUndefined();
  });

  it("falls back safely for unknown or missing theme names", () => {
    for (const value of [undefined, null, "", "   ", "made-up", 42]) {
      expect(resolveThemeName(value)).toBe(DEFAULT_THEME_NAME);
      expect(getTheme(value).name).toBe(DEFAULT_THEME_NAME);
      expect(getThemeTokens(value)).toEqual(getThemeTokens(DEFAULT_THEME_NAME));
    }
  });

  it("maps backend theme lists to known unique canonical names", () => {
    expect(
      resolveAvailableThemes([
        "dracula",
        "DRACULA",
        "default",
        "unknown",
        "nord",
      ]),
    ).toEqual(["dracula", DEFAULT_THEME_NAME, "nord"]);
    expect(resolveAvailableThemes(["unknown"], ["nord"])).toEqual(["nord"]);
    expect(resolveAvailableThemes(undefined, ["unknown"])).toEqual([
      DEFAULT_THEME_NAME,
    ]);
  });
});

describe("theme switching through application state", () => {
  it("resolves tokens for each theme and updates them on theme events", () => {
    const opencode = getThemeTokens("opencode");
    const dracula = getThemeTokens("dracula");
    expect(dracula).not.toEqual(opencode);
    expect(dracula.background).not.toBe(opencode.background);

    let state = applyEvent(initialState, 0, {
      type: "hello",
      sessionId: "s1",
      cwd: "D:/project",
      model: "fake",
      provider: "test",
      mode: "build",
      theme: "dracula",
      themes: ["dracula", "nord", "made-up", "default"],
    });
    expect(state.theme).toBe("dracula");
    expect(state.availableThemes).toEqual(["dracula", "nord", "opencode"]);
    expect(getThemeTokens(state.theme)).toEqual(dracula);

    state = applyEvent(state, 1, {
      type: "theme_updated",
      theme: "north-pole",
    });
    expect(state.theme).toBe(DEFAULT_THEME_NAME);

    state = applyEvent(state, 2, {
      type: "theme_updated",
      theme: "light",
      themes: ["light", "dark"],
    });
    expect(state.theme).toBe("light");
    expect(state.availableThemes).toEqual(["light", "dark"]);
    expect(getThemeTokens(state.theme)).toEqual(getThemeTokens("light"));
  });

  it("provides theme tokens through the React context value helper", () => {
    const context = createThemeContextValue("tokyo-night");
    expect(context.name).toBe("tokyo-night");
    expect(context.tokens).toEqual(getThemeTokens("tokyo-night"));
    expect(context.availableThemes).toEqual(
      expect.arrayContaining(["dark", "light", "opencode"]),
    );

    const fallback = createThemeContextValue("missing");
    expect(fallback.name).toBe(DEFAULT_THEME_NAME);
    expect(fallback.tokens).toEqual(getThemeTokens(DEFAULT_THEME_NAME));
  });
});

describe("UI component color hygiene", () => {
  it("contains no hardcoded palette literals in TSX components", () => {
    const here = dirname(fileURLToPath(import.meta.url));
    const uiRoot = resolve(here, "../..");
    const tsxFiles = [
      ...collectTsxFiles(join(uiRoot, "src")),
      ...collectTsxFiles(join(uiRoot, "scripts")),
    ];
    const paletteLiteral = /#[0-9a-fA-F]{3,8}\b|\brgba?\s*\(|\bhsla?\s*\(/g;

    for (const file of tsxFiles) {
      const source = readFileSync(file, "utf8");
      const matches = source.match(paletteLiteral);
      expect(
        matches,
        `hardcoded palette literal(s) in ${relative(uiRoot, file)}: ${matches?.join(", ")}`,
      ).toBeNull();
    }
  });

  it("uses semantic theme tokens in the application shell", () => {
    const moduleDir = dirname(fileURLToPath(import.meta.url));
    const appSource = readFileSync(join(moduleDir, "../app/App.tsx"), "utf8");
    const shellSource = readFileSync(
      join(moduleDir, "../app/AppShell.tsx"),
      "utf8",
    );
    const headerSource = readFileSync(
      join(moduleDir, "../components/Header.tsx"),
      "utf8",
    );
    const welcomeSource = readFileSync(
      join(moduleDir, "../components/Welcome.tsx"),
      "utf8",
    );

    expect(appSource).toContain("ThemeProvider");
    expect(shellSource).toContain("useTheme");
    expect(shellSource).toContain("tokens.background");
    expect(headerSource).toContain("tokens.border");
    expect(welcomeSource).toContain("tokens.accent");
  });
});
