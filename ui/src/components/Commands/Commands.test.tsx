import { describe, expect, it } from "vitest";
import { collectText, findById, requireElement } from "../../test-utils/tree";
import { getThemeTokens } from "../../themes";
import { filterSlashCommands, parseSlashCommand, SLASH_COMMANDS } from "./commands";
import { COMMAND_PALETTE_ID, CommandPaletteView } from "./CommandPalette";
import { CommandFeedbackView } from "./CommandFeedback";

describe("slash command surfaces", () => {
  it("discovers all supported commands and filters descriptions/names", () => {
    expect(SLASH_COMMANDS.map((command) => command.name)).toEqual([
      "help",
      "theme",
      "mode",
      "thinking",
      "activity",
      "status",
      "tools",
      "undo",
      "clear",
      "exit",
    ]);
    expect(filterSlashCommands("/th").map((command) => command.name)).toContain(
      "thinking",
    );
    expect(filterSlashCommands("session")).toContainEqual(
      expect.objectContaining({ name: "status" }),
    );
  });

  it("parses command name and argument without executing frontend logic", () => {
    expect(parseSlashCommand("/theme opencode")).toEqual({
      name: "theme",
      argument: "opencode",
    });
    expect(parseSlashCommand("/help")).toEqual({ name: "help" });
    expect(parseSlashCommand("ordinary text")).toBeNull();
  });

  it("renders palette rows and empty state", () => {
    const palette = (
      <CommandPaletteView
        query=""
        selectedIndex={0}
        commands={SLASH_COMMANDS}
        tokens={getThemeTokens("opencode")}
      />
    );
    expect(requireElement(findById(palette, COMMAND_PALETTE_ID))).toBeTruthy();
    expect(collectText(palette)).toContain("/help");
    expect(collectText(palette)).toContain("/exit");

    const empty = (
      <CommandPaletteView
        query="session"
        selectedIndex={0}
        commands={[]}
        tokens={getThemeTokens("opencode")}
      />
    );
    expect(collectText(empty)).toContain("No matching commands");
  });

  it("renders latest command output and errors", () => {
    const feedback = (
      <CommandFeedbackView
        results={[
          { id: "c1", name: "help", success: true, output: "Commands:" },
        ]}
        tokens={getThemeTokens("opencode")}
      />
    );
    expect(collectText(feedback)).toContain("Commands:");

    const error = (
      <CommandFeedbackView
        results={[
          { id: "c2", name: "theme", success: false, error: "Unknown theme" },
        ]}
        tokens={getThemeTokens("opencode")}
      />
    );
    expect(collectText(error)).toContain("Unknown theme");
  });
});
