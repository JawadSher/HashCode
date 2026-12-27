export type SlashCommandDefinition = {
  name: string;
  description: string;
};

export const SLASH_COMMANDS: readonly SlashCommandDefinition[] = [
  { name: "help", description: "Show the command list" },
  { name: "theme", description: "List themes or switch with /theme <name>" },
  { name: "mode", description: "Show or switch the agent mode" },
  { name: "thinking", description: "Alias for observable tool activity" },
  { name: "activity", description: "Show or hide observable tool activity" },
  { name: "status", description: "Show the current session state" },
  { name: "tools", description: "Alias for /activity" },
  { name: "undo", description: "Undo tracked session changes" },
  { name: "clear", description: "Clear the terminal" },
  { name: "exit", description: "Leave HashCode" },
];

export function filterSlashCommands(
  query: string,
): SlashCommandDefinition[] {
  const normalized = query.trim().toLowerCase().replace(/^\/+/, "").split(/\s+/)[0] ?? "";
  return SLASH_COMMANDS.filter(
    (command) =>
      normalized.length === 0 ||
      command.name.includes(normalized) ||
      command.description.toLowerCase().includes(normalized),
  );
}

export function parseSlashCommand(
  text: string,
): { name: string; argument?: string } | null {
  const trimmed = text.trim();
  if (!trimmed.startsWith("/")) return null;
  const [rawName, ...rest] = trimmed.slice(1).split(/\s+/);
  if (!rawName) return null;
  const argument = rest.join(" ").trim();
  return argument.length > 0
    ? { name: rawName.toLowerCase(), argument }
    : { name: rawName.toLowerCase() };
}
