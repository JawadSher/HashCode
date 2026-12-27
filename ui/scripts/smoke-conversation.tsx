/**
 * Headless renderer smoke test for the TASK-020 conversation view.
 *
 * Run with a supported OpenTUI runtime, e.g.:
 *   bun scripts/smoke-conversation.tsx
 */
import { testRender } from "@opentui/react/test-utils";
import { App } from "../src/app/App";
import { initialState, type AppState } from "../src/state";

const fullState: AppState = {
  ...initialState,
  model: "llama-3.3",
  provider: "groq",
  mode: "build",
  sessionId: "abc123def456ghi789",
  cwd: "D:/projects/demo",
  messages: [
    { id: "u1", role: "user", text: "Please fix the parser" },
    {
      id: "a1",
      role: "assistant",
      text:
        "I found the issue.\n\n- Updated `parser.ts`\n- Added tests\n\n" +
        "```ts\nconst fixed = true;\n```",
    },
    { id: "t1", role: "tool", text: "read_file: src/parser.ts\nparsed file" },
    { id: "e1", role: "error", text: "Legacy check failed once" },
    {
      id: "r1",
      role: "final_report",
      text: "Parser fixed",
      details: "All tests pass",
      success: true,
    },
  ],
};

const longState: AppState = {
  ...initialState,
  model: "llama-3.3",
  provider: "groq",
  mode: "build",
  sessionId: "abc123def456ghi789",
  cwd: "D:/projects/demo",
  messages: [
    {
      id: "a1",
      role: "assistant",
      text:
        "Streaming " +
        "wrapping-test-".repeat(12) +
        "\n\n```ts\nconst veryLongValue = '" +
        "z".repeat(90) +
        "';\n```",
      streaming: true,
    },
  ],
};

async function capture(state: AppState, width: number, height: number): Promise<string> {
  const setup = await testRender(<App state={state} />, { width, height });
  try {
    await setup.renderOnce();
    return setup.captureCharFrame();
  } finally {
    await setup.dispose();
  }
}

// TASK-021/022 add composer, loading, and status chrome around the
// conversation, so use a taller viewport to keep all message variants
// visible alongside the shell regions.
const wideFrame = await capture(fullState, 100, 40);
for (const expected of [
  "HashCode",
  "You",
  "Please fix the parser",
  "I found the issue.",
  "Updated `parser.ts`",
  "const fixed = true;",
  "Tool",
  "read_file: src/parser.ts",
  "Error",
  "Final report",
  "Parser fixed",
]) {
  if (!wideFrame.includes(expected)) {
    throw new Error(`Wide conversation frame missing '${expected}':\n${wideFrame}`);
  }
}

const compactFrame = await capture(longState, 40, 24);
if (!compactFrame.includes("HashCode")) {
  throw new Error(`Compact conversation frame missing header:\n${compactFrame}`);
}
if (!compactFrame.includes("Streaming")) {
  throw new Error(`Compact conversation frame missing streaming content:\n${compactFrame}`);
}
if (!compactFrame.includes("▌")) {
  throw new Error(`Compact conversation frame missing streaming cursor:\n${compactFrame}`);
}
const overflowingLine = compactFrame
  .split("\n")
  .find((line) => line.length > 40);
if (overflowingLine !== undefined) {
  throw new Error(
    `Compact frame line exceeded 40 columns (${overflowingLine.length}):\n${compactFrame}`,
  );
}

console.log("OpenTUI conversation smoke PASS");
