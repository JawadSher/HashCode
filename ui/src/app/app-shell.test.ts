import { createElement, isValidElement, type ReactElement, type ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { AppShellView } from "./AppShell";
import { resolveResponsiveLayout } from "./layout";
import { HeaderView } from "../components/Header";
import { WelcomeView, WELCOME_HINT, WELCOME_PROMPT } from "../components/Welcome";
import { initialState, type AppState } from "../state";
import { getThemeTokens } from "../themes";

type InspectableProps = {
  id?: string;
  children?: ReactNode;
  [key: string]: unknown;
};

type InspectableElement = ReactElement<InspectableProps>;

const tokens = getThemeTokens("opencode");
const wideLayout = resolveResponsiveLayout(100, 30);

const populatedState: AppState = {
  ...initialState,
  model: "llama-3.3",
  provider: "groq",
  mode: "build",
  sessionId: "abc123def456ghi789",
  cwd: "D:/projects/demo",
};

function requireElement(node: ReactNode): InspectableElement {
  if (!isValidElement(node)) {
    throw new Error("expected a React element");
  }
  return node as InspectableElement;
}

function expandElement(node: ReactNode): ReactNode {
  if (!isValidElement(node)) return node;
  const element = node as InspectableElement;
  if (typeof element.type === "function") {
    return (element.type as (props: InspectableProps) => ReactNode)(
      element.props,
    );
  }
  return element;
}

function collectText(node: ReactNode): string {
  const expanded = expandElement(node);
  if (expanded !== node) return collectText(expanded);
  if (node === null || node === undefined || typeof node === "boolean") {
    return "";
  }
  if (typeof node === "string" || typeof node === "number") {
    return String(node);
  }
  if (Array.isArray(node)) return node.map(collectText).join("");
  if (isValidElement(node)) {
    return collectText((node.props as InspectableProps).children);
  }
  return "";
}

function findById(node: ReactNode, id: string): InspectableElement | undefined {
  const expanded = expandElement(node);
  if (expanded !== node) return findById(expanded, id);
  if (Array.isArray(node)) {
    for (const child of node) {
      const found = findById(child, id);
      if (found) return found;
    }
    return undefined;
  }
  if (!isValidElement(node)) return undefined;
  const element = node as InspectableElement;
  if (element.props.id === id) return element;
  return findById(element.props.children, id);
}

describe("resolveResponsiveLayout", () => {
  it("keeps representative narrow, short, and wide terminal layouts usable", () => {
    for (const [width, height] of [[40, 12], [56, 18], [80, 24], [120, 40]]) {
      const layout = resolveResponsiveLayout(width, height);
      expect(layout.width).toBe(width);
      expect(layout.height).toBe(height);
      expect(layout.shellRegionsMinHeight).toBeGreaterThanOrEqual(4);
    }
    expect(resolveResponsiveLayout(40, 12)).toMatchObject({
      narrow: true,
      short: true,
      compact: true,
      horizontalPadding: 1,
    });
    expect(resolveResponsiveLayout(120, 40)).toMatchObject({
      narrow: false,
      short: false,
      compact: false,
    });
  });

  it("uses the documented 56x18 compact baseline", () => {
    expect(resolveResponsiveLayout(56, 18)).toMatchObject({
      width: 56,
      height: 18,
      narrow: false,
      short: false,
      compact: false,
      horizontalPadding: 2,
      headerPaddingTop: 1,
      showHeaderSubtitle: true,
      showHeaderMetadata: true,
      showHeaderSession: false,
      showWelcomeContext: true,
      showWelcomeHints: true,
    });
    expect(resolveResponsiveLayout(100, 30)).toMatchObject({
      compact: false,
      showHeaderSession: true,
    });
  });

  it("marks narrow and short terminals compact with reduced chrome", () => {
    expect(resolveResponsiveLayout(55, 30)).toMatchObject({
      narrow: true,
      short: false,
      compact: true,
      horizontalPadding: 1,
      headerPaddingTop: 0,
      showHeaderSubtitle: false,
      showHeaderMetadata: false,
      showWelcomeContext: true,
      showWelcomeHints: false,
    });
    expect(resolveResponsiveLayout(100, 17)).toMatchObject({
      narrow: false,
      short: true,
      compact: true,
      headerPaddingTop: 0,
      showHeaderMetadata: false,
      showWelcomeContext: false,
      showWelcomeHints: false,
    });
    expect(resolveResponsiveLayout(Number.NaN, -4)).toMatchObject({
      width: 0,
      height: 0,
      compact: true,
      narrow: true,
      short: true,
    });
  });
});

describe("HeaderView", () => {
  it("renders brand and metadata using theme tokens on wide terminals", () => {
    const tree = requireElement(
      HeaderView({
        state: populatedState,
        tokens,
        layout: wideLayout,
      }),
    );
    const text = collectText(tree);

    expect(text).toContain("HashCode");
    expect(text).toContain("/ coding agent");
    expect(text).toContain("llama-3.3");
    expect(text).toContain("groq");
    expect(text).toContain("build");
    expect(text).toContain("session abc123def45…");
    expect(tree.props.borderColor).toBe(tokens.border);
    expect(tree.props.border).toEqual(["bottom"]);
  });

  it("shows loading fallbacks when state fields are empty", () => {
    const tree = requireElement(
      HeaderView({
        state: initialState,
        tokens,
        layout: wideLayout,
      }),
    );
    const text = collectText(tree);

    expect(text).toContain("Model loading");
    expect(text).toContain("Provider loading");
    expect(text).toContain("build");
    expect(text).toContain("session loading");
  });

  it("hides nonessential metadata in compact mode", () => {
    const layout = resolveResponsiveLayout(48, 24);
    const tree = requireElement(
      HeaderView({ state: populatedState, tokens, layout }),
    );
    const text = collectText(tree);

    expect(text).toContain("HashCode");
    expect(text).not.toContain("/ coding agent");
    expect(text).not.toContain("llama-3.3");
    expect(text).not.toContain("groq");
    expect(text).not.toContain("session");
    expect(tree.props.border).toBeUndefined();
    expect(tree.props.paddingTop).toBe(0);
  });
});

describe("WelcomeView", () => {
  it("renders brand, prompt, project context, and hints on wide terminals", () => {
    const tree = requireElement(
      WelcomeView({
        state: populatedState,
        tokens,
        layout: wideLayout,
      }),
    );
    const text = collectText(tree);

    expect(text).toContain("HashCode");
    expect(text).toContain(WELCOME_PROMPT);
    expect(text).toContain("D:/projects/demo");
    expect(text).toContain("build mode");
    expect(text).toContain(WELCOME_HINT);
    expect(tree.props.paddingTop).toBe(1);
  });

  it("keeps essential welcome content while hiding hints in compact mode", () => {
    const layout = resolveResponsiveLayout(48, 24);
    const tree = requireElement(
      WelcomeView({ state: populatedState, tokens, layout }),
    );
    const text = collectText(tree);

    expect(text).toContain("HashCode");
    expect(text).toContain(WELCOME_PROMPT);
    expect(text).toContain("D:/projects/demo");
    expect(text).not.toContain(WELCOME_HINT);
    expect(tree.props.paddingTop).toBe(0);
  });

  it("hides context below the compact height threshold", () => {
    const layout = resolveResponsiveLayout(100, 15);
    const tree = requireElement(
      WelcomeView({ state: populatedState, tokens, layout }),
    );
    const text = collectText(tree);

    expect(text).toContain("HashCode");
    expect(text).toContain(WELCOME_PROMPT);
    expect(text).not.toContain("D:/projects/demo");
    expect(text).not.toContain(WELCOME_HINT);
  });
});

describe("AppShellView", () => {
  it("composes header, default welcome body, and theme surfaces", () => {
    const tree = AppShellView({
      state: populatedState,
      tokens,
      layout: wideLayout,
    });
    const text = collectText(tree);

    expect(text).toContain("HashCode");
    expect(text).toContain("llama-3.3");
    expect(text).toContain(WELCOME_PROMPT);
    expect(text).toContain("D:/projects/demo");

    const shell = findById(tree, "app-shell");
    expect(shell?.props.backgroundColor).toBe(tokens.background);
    expect(shell?.props.paddingLeft).toBe(2);
    expect(findById(tree, "app-header")).toBeDefined();
    expect(findById(tree, "content-region")).toBeDefined();
    expect(findById(tree, "welcome")).toBeDefined();
    expect(findById(tree, "composer-region")).toBeUndefined();
    expect(findById(tree, "status-region")).toBeUndefined();
  });

  it("keeps the shell usable without metadata in compact terminals", () => {
    const layout = resolveResponsiveLayout(44, 14);
    const tree = AppShellView({
      state: populatedState,
      tokens,
      layout,
    });
    const text = collectText(tree);

    expect(text).toContain("HashCode");
    expect(text).toContain(WELCOME_PROMPT);
    expect(text).not.toContain("llama-3.3");
    expect(text).not.toContain("groq");
    expect(text).not.toContain(WELCOME_HINT);

    const shell = findById(tree, "app-shell");
    expect(shell?.props.paddingLeft).toBe(1);
  });

  it("exposes conversation, composer, and status composition slots", () => {
    const tree = AppShellView({
      state: populatedState,
      tokens,
      layout: wideLayout,
      conversation: createElement("text", null, "conversation-slot"),
      composer: createElement("text", null, "composer-slot"),
      statusBar: createElement("text", null, "status-slot"),
    });
    const text = collectText(tree);

    expect(text).toContain("conversation-slot");
    expect(text).not.toContain(WELCOME_PROMPT);
    expect(text).toContain("composer-slot");
    expect(text).toContain("status-slot");
    expect(findById(tree, "composer-region")).toBeDefined();
    expect(findById(tree, "status-region")).toBeDefined();
  });
});
