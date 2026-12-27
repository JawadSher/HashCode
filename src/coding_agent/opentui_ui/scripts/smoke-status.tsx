/**
 * Headless renderer smoke test for TASK-022 tool activity, status bar,
 * loading, and error components.
 *
 *   bun scripts/smoke-status.tsx
 */
import { testRender } from "@opentui/react/test-utils";
import { App } from "../src/app/App";
import { ToolActivityPanel } from "../src/components/ToolActivity";
import { applyEvent, initialState, recordAppError, type AppState } from "../src/state";
import { ThemeProvider } from "../src/themes";

let state: AppState = initialState;
state = applyEvent(state, 0, {
  type: "hello",
  sessionId: "abc123def456ghi789",
  cwd: "D:/projects/demo",
  model: "llama-3.3",
  provider: "groq",
  mode: "build",
});
state = applyEvent(state, 1, {
  type: "tool_start",
  id: "read-1",
  name: "read_file",
  summary: "Reading parser source",
  target: "src/parser.ts",
});
state = applyEvent(state, 2, {
  type: "tool_end",
  id: "read-1",
  summary: "Read 120 lines from src/parser.ts",
  success: true,
});
state = applyEvent(state, 3, {
  type: "tool_start",
  id: "test-2",
  name: "run_tests",
  summary: "Running the test suite with a deliberately long summary " + "x".repeat(200),
  target: "tests/very/long/target/path/that/must/be/bounded.ts",
});
state = applyEvent(state, 4, {
  type: "status",
  status: "tool",
  detail: "Running tests for parser changes",
});
state = recordAppError(state, {
  id: "smoke-error",
  source: "backend",
  message: "Backend reported a recoverable warning: " + "error detail ".repeat(30),
  code: "E_SMOKE",
  detail: "Trace detail " + "y".repeat(300),
});

function assert(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message);
}

// Wide application frame.
const wideSetup = await testRender(<App state={state} />, {
  width: 100,
  height: 36,
});
let wideFrame = "";
try {
  await wideSetup.renderOnce();
  wideFrame = wideSetup.captureCharFrame();
} finally {
  await wideSetup.dispose();
}
for (const expected of [
  "HashCode",
  "Tool activity",
  "2 calls · 1 running · 1 completed",
  "Running tool…",
  "● connected",
  "⚙ tool",
  "build",
  "groq / llama-3.3",
  "abc123def45…",
  "Running tests for parser changes",
  "Backend error",
  "[dismiss]",
  "E_SMOKE",
]) {
  assert(wideFrame.includes(expected), `Wide frame missing '${expected}':\n${wideFrame}`);
}
assert(
  wideFrame.split("\n").every((line) => line.length <= 100),
  `Wide frame exceeded 100 columns:\n${wideFrame}`,
);

// Expanded activity panel rendered through the real OpenTUI scrollbox.
const expandedSetup = await testRender(
  <ThemeProvider theme={state.theme} availableThemes={state.availableThemes}>
    <box width="100%" height="100%" flexDirection="column">
      <ToolActivityPanel state={state} defaultExpanded />
    </box>
  </ThemeProvider>,
  { width: 90, height: 14 },
);
let expandedFrame = "";
try {
  await expandedSetup.renderOnce();
  expandedFrame = expandedSetup.captureCharFrame();
} finally {
  await expandedSetup.dispose();
}
for (const expected of [
  "Tool activity",
  "✓ completed",
  "◌ running",
  "read_file",
  "src/parser.ts",
  "run_tests",
  "tests/very/long/t…",
  "collapse",
]) {
  assert(
    expandedFrame.includes(expected),
    `Expanded frame missing '${expected}':\n${expandedFrame}`,
  );
}
assert(
  !expandedFrame.includes("x".repeat(150)),
  `Expanded frame leaked unbounded summary:\n${expandedFrame}`,
);
assert(
  expandedFrame.split("\n").every((line) => line.length <= 90),
  `Expanded frame exceeded 90 columns:\n${expandedFrame}`,
);

// Compact narrow application frame: no horizontal overflow, model/provider
// and session metadata hidden, essential status/connection labels retained.
const compactSetup = await testRender(<App state={state} />, {
  width: 40,
  height: 18,
});
let compactFrame = "";
try {
  await compactSetup.renderOnce();
  compactFrame = compactSetup.captureCharFrame();
} finally {
  await compactSetup.dispose();
}
for (const expected of ["connected", "tool", "build", "Running tool…", "Tool activity"]) {
  assert(
    compactFrame.includes(expected),
    `Compact frame missing '${expected}':\n${compactFrame}`,
  );
}
for (const hidden of ["groq", "llama-3.3", "session"]) {
  assert(
    !compactFrame.includes(hidden),
    `Compact frame should hide '${hidden}':\n${compactFrame}`,
  );
}
assert(
  compactFrame.split("\n").every((line) => line.length <= 40),
  `Compact frame exceeded 40 columns:\n${compactFrame}`,
);

console.log("OpenTUI status/activity smoke PASS");
