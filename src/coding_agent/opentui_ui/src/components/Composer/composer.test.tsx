import { describe, expect, it, vi } from "vitest";
import { resolveResponsiveLayout } from "../../app/layout";
import { getThemeTokens } from "../../themes";
import { collectText, findById, requireElement } from "../../test-utils/tree";
import {
  COMPOSER_FOOTER_ID,
  COMPOSER_ID,
  COMPOSER_INPUT_ID,
  ComposerView,
  composerBlockedNotice,
  composerHint,
  estimateComposerRows,
  getComposerInnerWidth,
  resolveComposerHeight,
  resolveComposerKey,
  resolveComposerMaxRows,
  validateComposerSubmission,
  type ComposerKeyLike,
} from "./index";

const tokens = getThemeTokens("opencode");
const wideLayout = resolveResponsiveLayout(100, 30);
const compactLayout = resolveResponsiveLayout(40, 14);

function key(overrides: Partial<ComposerKeyLike>): ComposerKeyLike {
  return { name: "", ...overrides };
}

describe("composer key resolution", () => {
  it("maps plain Enter to trimmed submission", () => {
    expect(
      resolveComposerKey(key({ name: "return" }), { draft: "  hello world  " }),
    ).toEqual({ type: "submit", text: "hello world" });
    expect(
      resolveComposerKey(key({ name: "kpenter" }), { draft: "  one\ntwo  " }),
    ).toEqual({ type: "submit", text: "one\ntwo" });
  });

  it("ignores blank/whitespace-only submissions", () => {
    expect(resolveComposerKey(key({ name: "return" }), { draft: "" })).toEqual({
      type: "ignore",
    });
    expect(
      resolveComposerKey(key({ name: "return" }), { draft: "   \n\t " }),
    ).toEqual({ type: "ignore" });
    expect(validateComposerSubmission("   ")).toEqual({
      ok: false,
      reason: "blank",
    });
  });

  it("inserts newlines for Shift/Ctrl/Alt+Enter and linefeed without submitting", () => {
    for (const modified of [
      key({ name: "return", shift: true }),
      key({ name: "return", ctrl: true }),
      key({ name: "return", meta: true }),
      key({ name: "return", option: true }),
      key({ name: "kpenter", shift: true }),
    ]) {
      expect(resolveComposerKey(modified, { draft: "text" })).toEqual({
        type: "newline",
      });
    }
    expect(resolveComposerKey(key({ name: "linefeed" }), { draft: "" })).toEqual({
      type: "newline",
    });
  });

  it("preserves drafts and blocks submission while busy or disconnected", () => {
    expect(
      resolveComposerKey(key({ name: "return" }), {
        draft: "keep this draft",
        busy: true,
      }),
    ).toEqual({ type: "blocked", reason: "busy" });
    expect(
      resolveComposerKey(key({ name: "return" }), {
        draft: "keep this draft",
        disabled: true,
      }),
    ).toEqual({ type: "blocked", reason: "disabled" });
    expect(validateComposerSubmission("keep", { busy: true })).toEqual({
      ok: false,
      reason: "busy",
    });
    expect(
      validateComposerSubmission("keep", { busy: true, disabled: true }),
    ).toEqual({ ok: false, reason: "disabled" });
  });

  it("maps Esc to cancel, Ctrl+P to the palette hook, and leaves Ctrl+C alone", () => {
    expect(resolveComposerKey(key({ name: "escape" }), { draft: "draft" })).toEqual({
      type: "cancel",
    });
    expect(resolveComposerKey(key({ name: "p", ctrl: true }), { draft: "" })).toEqual({
      type: "command_palette",
    });
    expect(resolveComposerKey(key({ name: "c", ctrl: true }), { draft: "" })).toBeNull();
    expect(resolveComposerKey(key({ name: "p" }), { draft: "" })).toBeNull();
    expect(resolveComposerKey(key({ name: "escape", ctrl: true }), { draft: "" })).toBeNull();
  });
});

describe("composer sizing and hints", () => {
  it("estimates wrapped rows and clamps to bounded growth", () => {
    expect(estimateComposerRows("", 20)).toBe(1);
    expect(estimateComposerRows("one\ntwo", 20)).toBe(2);
    expect(estimateComposerRows("abcdefghijklmnopqrstuvwxyz", 10)).toBe(3);
    expect(estimateComposerRows("one two three four", 8)).toBe(3);

    expect(resolveComposerHeight("", 30, 6)).toBe(1);
    expect(resolveComposerHeight("1\n2\n3\n4\n5\n6\n7\n8", 30, 6)).toBe(6);
    expect(resolveComposerHeight("1\n2\n3\n4", 30, 3)).toBe(3);
  });

  it("bounds max rows for compact/short terminals", () => {
    expect(resolveComposerMaxRows(30, false)).toBe(6);
    expect(resolveComposerMaxRows(14, true)).toBe(3);
    expect(resolveComposerMaxRows(8, true)).toBe(2);
    expect(resolveComposerMaxRows(3, true)).toBe(1);
    expect(resolveComposerMaxRows(30, false, 2)).toBe(2);
  });

  it("produces discoverable hints for wide and narrow terminals", () => {
    expect(composerHint(70)).toContain("Enter send");
    expect(composerHint(70)).toContain("Shift+Enter newline");
    expect(composerHint(70)).toContain("Ctrl+P commands");
    expect(composerHint(70)).toContain("Esc clear/cancel");
    expect(composerHint(30)).toBe("Enter send · Shift+Enter newline");
    expect(composerHint(20)).toBe("Enter send");
    expect(getComposerInnerWidth(40, 1)).toBe(34);
  });

  it("reports explicit blocked notices without silent draft loss", () => {
    expect(composerBlockedNotice({})).toBeNull();
    expect(composerBlockedNotice({ busy: true })).toContain("draft preserved");
    expect(composerBlockedNotice({ busy: true })).toContain("submit paused");
    expect(composerBlockedNotice({ disabled: true })).toContain("Not connected");
    expect(composerBlockedNotice({ busy: true, disabled: true })).toContain(
      "Not connected and agent busy",
    );
  });
});

describe("ComposerView", () => {
  it("renders a themed, focused textarea with bounded multiline height", () => {
    const draft = "line one\nline two\nline three";
    const tree = requireElement(
      ComposerView({
        draft,
        tokens,
        layout: wideLayout,
      }),
    );
    const composer = findById(tree, COMPOSER_ID);
    const input = findById(tree, COMPOSER_INPUT_ID);
    const footer = findById(tree, COMPOSER_FOOTER_ID);

    expect(composer?.props.backgroundColor).toBe(tokens.panel);
    expect(composer?.props.borderColor).toBe(tokens.panelBorder);
    expect(composer?.props.flexShrink).toBe(0);
    expect(input).toBeDefined();
    expect(input?.props.initialValue).toBe(draft);
    expect(input?.props.focused).toBe(true);
    expect(input?.props.height).toBe(3);
    expect(input?.props.maxHeight).toBe(6);
    expect(input?.props.textColor).toBe(tokens.text);
    expect(input?.props.focusedTextColor).toBe(tokens.text);
    expect(input?.props.backgroundColor).toBe(tokens.panel);
    expect(input?.props.placeholderColor).toBe(tokens.muted);
    expect(input?.props.cursorColor).toBe(tokens.focus);
    expect(input?.props.selectionBg).toBe(tokens.selection);
    expect(input?.props.wrapMode).toBe("word");
    expect(footer).toBeDefined();
  });

  it("shows normal hints and hides blocked notices while idle", () => {
    const tree = requireElement(
      ComposerView({
        draft: "",
        tokens,
        layout: wideLayout,
      }),
    );
    const text = collectText(tree);
    expect(text).toContain("Enter send");
    expect(text).toContain("Shift+Enter newline");
    expect(text).toContain("Ctrl+P commands");
    expect(text).toContain("Esc clear/cancel");
    expect(findById(tree, "composer-notice")).toBeUndefined();
  });

  it("shows warning-colored notices for busy and disconnected states while keeping the draft", () => {
    for (const availability of [{ busy: true }, { disabled: true }]) {
      const tree = requireElement(
        ComposerView({
          draft: "unsent draft",
          tokens,
          layout: compactLayout,
          ...availability,
        }),
      );
      const input = findById(tree, COMPOSER_INPUT_ID);
      const notice = findById(tree, "composer-notice");
      const text = collectText(tree);

      expect(input?.props.initialValue).toBe("unsent draft");
      expect(notice).toBeDefined();
      expect(notice?.props.fg).toBe(tokens.warning);
      expect(text).toContain("draft preserved");
      expect(text).toContain("submit paused");
      expect(text).toContain("Enter send");
    }
  });

  it("keeps compact layouts narrow-safe with short hints", () => {
    const tree = requireElement(
      ComposerView({
        draft: "line one\nline two\nline three\nline four",
        tokens,
        layout: compactLayout,
      }),
    );
    const input = findById(tree, COMPOSER_INPUT_ID);
    const text = collectText(tree);

    expect(compactLayout.compact).toBe(true);
    expect(input?.props.height).toBe(3);
    expect(input?.props.maxHeight).toBe(3);
    expect(text).toContain("Enter send");
    expect(text).toContain("Shift+Enter newline");
    expect(text).not.toContain("Ctrl+P commands");
  });

  it("forwards content and key handlers and supports an injected ref", () => {
    const onKeyDown = vi.fn();
    const onContentChange = vi.fn();
    const ref = { current: null };
    const tree = requireElement(
      ComposerView({
        draft: "",
        tokens,
        layout: wideLayout,
        inputRef: ref,
        onKeyDown,
        onContentChange,
      }),
    );
    const input = findById(tree, COMPOSER_INPUT_ID);
    expect(input?.props.ref).toBe(ref);
    (input?.props.onKeyDown as (event: unknown) => void)({ name: "return" });
    (input?.props.onContentChange as () => void)();
    expect(onKeyDown).toHaveBeenCalledTimes(1);
    expect(onContentChange).toHaveBeenCalledTimes(1);
  });
});
