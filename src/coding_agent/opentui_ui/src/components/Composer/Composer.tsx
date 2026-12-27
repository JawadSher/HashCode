import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type RefObject,
} from "react";
import type { KeyEvent, TextareaRenderable } from "@opentui/core";
import { useTerminalDimensions } from "@opentui/react";
import { resolveResponsiveLayout, type ResponsiveLayout } from "../../app/layout";
import { useTheme } from "../../themes";
import type { ThemeTokens } from "../../themes/tokens";
import {
  composerBlockedNotice,
  composerHint,
  getComposerInnerWidth,
  resolveComposerHeight,
  resolveComposerKey,
  resolveComposerMaxRows,
} from "./composer-utils";

export const COMPOSER_ID = "composer";
export const COMPOSER_INPUT_ID = "composer-input";
export const COMPOSER_FOOTER_ID = "composer-footer";

export type ComposerProps = {
  /** Called with trimmed, non-empty draft text when Enter submits. */
  onSubmit: (text: string) => void;
  /** Called on Esc after the draft is cleared; parent may cancel active work. */
  onCancel?: () => void;
  /** Placeholder hook for TASK-024 command palette integration (Ctrl+P). */
  onCommandPalette?: () => void;
  /** Optional draft-change callback for parent surfaces such as TASK-024. */
  onDraftChange?: (text: string) => void;
  /** Agent is busy; draft stays editable and preserved but Enter submission pauses. */
  busy?: boolean;
  /** Backend is not connected/ready; draft is preserved but submission pauses. */
  disabled?: boolean;
  /** Initial draft for tests or restored composer sessions. */
  initialDraft?: string;
  /** Bounds composer growth; additional lines scroll inside the textarea. */
  maxRows?: number;
  /** Whether the input should request focus when mounted/updated. */
  focused?: boolean;
};

export type ComposerViewProps = {
  draft: string;
  tokens: ThemeTokens;
  layout: ResponsiveLayout;
  busy?: boolean;
  disabled?: boolean;
  maxRows?: number;
  focused?: boolean;
  inputRef?: RefObject<TextareaRenderable | null>;
  onContentChange?: () => void;
  onKeyDown?: (event: KeyEvent) => void;
};

export function ComposerView({
  draft,
  tokens,
  layout,
  busy = false,
  disabled = false,
  maxRows = 6,
  focused = true,
  inputRef,
  onContentChange,
  onKeyDown,
}: ComposerViewProps) {
  const innerWidth = getComposerInnerWidth(layout.width, layout.horizontalPadding);
  const resolvedMaxRows = resolveComposerMaxRows(layout.height, layout.compact, maxRows);
  const height = resolveComposerHeight(draft, innerWidth, resolvedMaxRows);
  const notice = composerBlockedNotice({ busy, disabled });
  const hint = composerHint(innerWidth);

  return (
    <box
      id={COMPOSER_ID}
      flexDirection="column"
      width="100%"
      flexShrink={0}
      backgroundColor={tokens.panel}
      border={["left", "right", "top", "bottom"]}
      borderStyle="single"
      borderColor={tokens.panelBorder}
      paddingLeft={1}
      paddingRight={1}
      paddingTop={0}
      paddingBottom={0}
    >
      <textarea
        id={COMPOSER_INPUT_ID}
        ref={inputRef}
        initialValue={draft}
        width="100%"
        height={height}
        maxHeight={resolvedMaxRows}
        flexShrink={0}
        wrapMode="word"
        focused={focused}
        placeholder="Message HashCode… (/ for commands)"
        placeholderColor={tokens.muted}
        textColor={tokens.text}
        focusedTextColor={tokens.text}
        backgroundColor={tokens.panel}
        focusedBackgroundColor={tokens.panel}
        selectionBg={tokens.selection}
        selectionFg={tokens.text}
        cursorColor={tokens.focus}
        cursorStyle={{ style: "line", blinking: true }}
        onContentChange={onContentChange}
        onKeyDown={onKeyDown}
      />
      <box
        id={COMPOSER_FOOTER_ID}
        flexDirection="column"
        width="100%"
        flexShrink={0}
      >
        {notice !== null ? (
          <text
            id="composer-notice"
            fg={tokens.warning}
            wrapMode="word"
          >
            {notice}
          </text>
        ) : null}
        <text
          id="composer-hint"
          fg={tokens.muted}
          wrapMode="word"
        >
          {hint}
        </text>
      </box>
    </box>
  );
}

export function Composer({
  onSubmit,
  onCancel,
  onCommandPalette,
  onDraftChange,
  busy = false,
  disabled = false,
  initialDraft = "",
  maxRows = 6,
  focused = true,
}: ComposerProps) {
  const { tokens } = useTheme();
  const dimensions = useTerminalDimensions();
  const layout = useMemo(
    () => resolveResponsiveLayout(dimensions.width, dimensions.height),
    [dimensions.width, dimensions.height],
  );
  const inputRef = useRef<TextareaRenderable | null>(null);
  const [draft, setDraft] = useState(initialDraft);
  const draftRef = useRef(draft);

  const applyDraft = useCallback(
    (next: string) => {
      if (draftRef.current === next) return;
      draftRef.current = next;
      setDraft(next);
      onDraftChange?.(next);
    },
    [onDraftChange],
  );

  const updateDraft = useCallback(
    (next: string) => {
      const input = inputRef.current;
      if (input && input.plainText !== next) {
        input.setText(next);
      }
      applyDraft(next);
    },
    [applyDraft],
  );

  // Keep React's draft source of truth and the native textarea buffer in sync
  // when the draft is changed programmatically (clear/cancel/external update).
  useEffect(() => {
    const input = inputRef.current;
    if (!input) return;
    if (input.plainText !== draft) {
      input.setText(draft);
      draftRef.current = draft;
    }
  }, [draft]);

  const handleContentChange = useCallback(() => {
    const next = inputRef.current?.plainText ?? "";
    applyDraft(next);
  }, [applyDraft]);

  const handleKeyDown = useCallback(
    (event: KeyEvent) => {
      const currentDraft = inputRef.current?.plainText ?? draftRef.current;
      const action = resolveComposerKey(event, {
        draft: currentDraft,
        busy,
        disabled,
      });
      if (action === null) return;

      // Only keys this composer owns are prevented; Ctrl+C and other global
      // shortcuts remain available to the app-level key handler (TASK-026).
      event.preventDefault();

      switch (action.type) {
        case "command_palette":
          onCommandPalette?.();
          return;
        case "cancel":
          updateDraft("");
          onCancel?.();
          return;
        case "newline": {
          const input = inputRef.current;
          if (!input) return;
          input.insertText("\n");
          applyDraft(input.plainText);
          return;
        }
        case "submit": {
          updateDraft("");
          onSubmit(action.text);
          return;
        }
        case "blocked":
        case "ignore":
          return;
      }
    },
    [
      applyDraft,
      busy,
      disabled,
      onCancel,
      onCommandPalette,
      onSubmit,
      updateDraft,
    ],
  );

  return (
    <ComposerView
      draft={draft}
      tokens={tokens}
      layout={layout}
      busy={busy}
      disabled={disabled}
      maxRows={maxRows}
      focused={focused}
      inputRef={inputRef}
      onContentChange={handleContentChange}
      onKeyDown={handleKeyDown}
    />
  );
}
