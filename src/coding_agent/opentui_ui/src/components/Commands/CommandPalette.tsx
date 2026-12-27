import { useMemo, useState } from "react";
import { useKeyboard } from "@opentui/react";
import type { KeyEvent } from "@opentui/core";
import { useTheme } from "../../themes";
import type { ThemeTokens } from "../../themes/tokens";
import {
  filterSlashCommands,
  parseSlashCommand,
  type SlashCommandDefinition,
} from "./commands";

export const COMMAND_PALETTE_ID = "command-palette";

export type CommandPaletteViewProps = {
  query: string;
  onQueryChange?: (text: string) => void;
  selectedIndex: number;
  commands: readonly SlashCommandDefinition[];
  tokens: ThemeTokens;
};

export function CommandPaletteView({
  query,
  onQueryChange,
  selectedIndex,
  commands,
  tokens,
}: CommandPaletteViewProps) {
  return (
    <box
      id={COMMAND_PALETTE_ID}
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
      <input
        value={query}
        focused
        width="100%"
        placeholder="/search commands"
        placeholderColor={tokens.muted}
        textColor={tokens.text}
        focusedTextColor={tokens.text}
        backgroundColor={tokens.panel}
        focusedBackgroundColor={tokens.panel}
        cursorColor={tokens.focus}
        onChange={onQueryChange}
      />
      {commands.length === 0 ? (
        <text fg={tokens.muted}>No matching commands</text>
      ) : (
        commands.map((command, index) => (
          <text
            key={command.name}
            fg={index === selectedIndex ? tokens.focus : tokens.secondary}
            wrapMode="none"
            truncate
            width="100%"
          >
            {index === selectedIndex ? "› " : "  "}/{command.name} —{" "}
            {command.description}
          </text>
        ))
      )}
    </box>
  );
}

export type CommandPaletteProps = {
  onInvoke: (name: string, argument?: string) => void;
  onClose?: () => void;
};

export function CommandPalette({ onInvoke, onClose }: CommandPaletteProps) {
  const { tokens } = useTheme();
  const [query, setQuery] = useState("");
  const [selectedIndex, setSelectedIndex] = useState(0);
  const commands = useMemo(() => filterSlashCommands(query), [query]);
  const safeIndex =
    commands.length === 0
      ? 0
      : Math.max(0, Math.min(selectedIndex, commands.length - 1));

  useKeyboard((event: KeyEvent) => {
    if (event.name === "escape" || event.name === "esc") {
      event.preventDefault();
      onClose?.();
      return;
    }
    if (event.name === "up") {
      event.preventDefault();
      setSelectedIndex((index) =>
        commands.length === 0 ? 0 : (index - 1 + commands.length) % commands.length,
      );
      return;
    }
    if (event.name === "down" || event.name === "tab") {
      event.preventDefault();
      setSelectedIndex((index) =>
        commands.length === 0 ? 0 : (index + 1) % commands.length,
      );
      return;
    }
    if ((event.name === "return" || event.name === "enter") &&
        (commands[safeIndex] !== undefined || query.trim().length > 0)) {
      event.preventDefault();
      const parsed = parseSlashCommand(
        query.trim().startsWith("/") ? query : `/${query}`,
      );
      if (parsed !== null) {
        onInvoke(parsed.name, parsed.argument);
      } else if (commands[safeIndex] !== undefined) {
        onInvoke(commands[safeIndex].name);
      }
    }
  });

  return (
    <CommandPaletteView
      query={query}
      onQueryChange={setQuery}
      selectedIndex={safeIndex}
      commands={commands}
      tokens={tokens}
    />
  );
}
