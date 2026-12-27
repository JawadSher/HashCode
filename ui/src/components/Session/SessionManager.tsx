import { useEffect, useState } from "react";
import { useKeyboard } from "@opentui/react";
import type { KeyEvent } from "@opentui/core";
import type { SessionInfo } from "../../protocol";
import { useTheme } from "../../themes";
import type { ThemeTokens } from "../../themes/tokens";

export const SESSION_MANAGER_ID = "session-manager";

export type SessionManagerViewProps = {
  sessions: readonly SessionInfo[];
  activeSessionId: string;
  loading: boolean;
  error?: string;
  selectedIndex: number;
  deleteConfirmationId?: string;
  tokens: ThemeTokens;
};

export function SessionManagerView({
  sessions,
  activeSessionId,
  loading,
  error,
  selectedIndex,
  deleteConfirmationId,
  tokens,
}: SessionManagerViewProps) {
  return (
    <box
      id={SESSION_MANAGER_ID}
      flexDirection="column"
      width="100%"
      flexShrink={0}
      backgroundColor={tokens.panel}
      border={["top", "bottom"]}
      borderStyle="single"
      borderColor={tokens.border}
      paddingLeft={1}
      paddingRight={1}
    >
      <text fg={tokens.text}>Sessions</text>
      {loading ? <text fg={tokens.muted}>Loading sessions…</text> : null}
      {error !== undefined ? <text fg={tokens.error}>{error}</text> : null}
      {!loading && error === undefined && sessions.length === 0 ? (
        <text fg={tokens.muted}>No sessions</text>
      ) : null}
      {sessions.map((session, index) => {
        const active = session.active === true || session.id === activeSessionId;
        const selected = index === selectedIndex;
        const confirming = deleteConfirmationId === session.id;
        return (
          <text
            key={session.id}
            fg={selected ? tokens.focus : active ? tokens.accent : tokens.secondary}
            wrapMode="none"
            truncate
            width="100%"
          >
            {selected ? "› " : "  "}{active ? "* " : "  "}{session.id}
            {session.title !== undefined ? ` — ${session.title}` : ""}
            {confirming ? " (press Delete again to confirm)" : ""}
          </text>
        );
      })}
      <text fg={tokens.muted}>
        ↑/↓ select · Enter resume · N new · Delete confirm · Esc close
      </text>
    </box>
  );
}

export type SessionManagerProps = {
  sessions: readonly SessionInfo[];
  activeSessionId: string;
  loading?: boolean;
  error?: string;
  onNew: () => void;
  onResume: (sessionId: string) => void;
  onDelete: (sessionId: string) => void;
  onRefresh?: () => void;
  onClose?: () => void;
};

export function SessionManager({
  sessions,
  activeSessionId,
  loading = false,
  error,
  onNew,
  onResume,
  onDelete,
  onRefresh,
  onClose,
}: SessionManagerProps) {
  const { tokens } = useTheme();
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [deleteConfirmationId, setDeleteConfirmationId] = useState<string>();
  const safeIndex =
    sessions.length === 0
      ? 0
      : Math.max(0, Math.min(selectedIndex, sessions.length - 1));

  useKeyboard((event: KeyEvent) => {
    if (event.name === "escape" || event.name === "esc") {
      event.preventDefault();
      onClose?.();
      return;
    }
    if (event.name === "up") {
      event.preventDefault();
      setSelectedIndex((index) =>
        sessions.length === 0 ? 0 : (index - 1 + sessions.length) % sessions.length,
      );
      return;
    }
    if (event.name === "down") {
      event.preventDefault();
      setSelectedIndex((index) =>
        sessions.length === 0 ? 0 : (index + 1) % sessions.length,
      );
      return;
    }
    if ((event.name === "n" || event.name === "N") && !event.ctrl) {
      event.preventDefault();
      onNew();
      return;
    }
    if ((event.name === "r" || event.name === "R") && !event.ctrl) {
      event.preventDefault();
      onRefresh?.();
      return;
    }
    const selected = sessions[safeIndex];
    if (selected === undefined) return;
    if (event.name === "return" || event.name === "enter") {
      event.preventDefault();
      onResume(selected.id);
      return;
    }
    if (event.name === "delete" || event.name === "backspace") {
      event.preventDefault();
      if (deleteConfirmationId === selected.id) {
        onDelete(selected.id);
        setDeleteConfirmationId(undefined);
      } else {
        setDeleteConfirmationId(selected.id);
      }
    }
  });

  useEffect(() => {
    if (deleteConfirmationId !== undefined &&
        !sessions.some((session) => session.id === deleteConfirmationId)) {
      setDeleteConfirmationId(undefined);
    }
  }, [deleteConfirmationId, sessions]);

  return (
    <SessionManagerView
      sessions={sessions}
      activeSessionId={activeSessionId}
      loading={loading}
      error={error}
      selectedIndex={safeIndex}
      deleteConfirmationId={deleteConfirmationId}
      tokens={tokens}
    />
  );
}
