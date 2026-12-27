/**
 * Headless renderer smoke test for the responsive application shell.
 *
 * Run with a supported OpenTUI runtime, e.g.:
 *   bun scripts/smoke-shell.tsx
 */
import { testRender } from "@opentui/react/test-utils";
import { App } from "../src/app/App";
import { initialState, type AppState } from "../src/state";

const state: AppState = {
  ...initialState,
  model: "llama-3.3",
  provider: "groq",
  mode: "build",
  sessionId: "abc123def456ghi789",
  cwd: "D:/projects/demo",
};

async function capture(width: number, height: number): Promise<string> {
  const setup = await testRender(<App state={state} />, { width, height });
  try {
    await setup.renderOnce();
    return setup.captureCharFrame();
  } finally {
    await setup.dispose();
  }
}

const wideFrame = await capture(100, 30);
for (const expected of [
  "HashCode",
  "coding agent",
  "llama-3.3",
  "groq",
  "build",
  "What would you like to work on?",
  "D:/projects/demo",
  "Ask about your project",
]) {
  if (!wideFrame.includes(expected)) {
    throw new Error(`Wide shell frame missing '${expected}':\n${wideFrame}`);
  }
}

const compactFrame = await capture(44, 14);
for (const expected of ["HashCode", "What would you like to work on?"]) {
  if (!compactFrame.includes(expected)) {
    throw new Error(`Compact shell frame missing '${expected}':\n${compactFrame}`);
  }
}
for (const hidden of ["coding agent", "llama-3.3", "groq", "Ask about your project"]) {
  if (compactFrame.includes(hidden)) {
    throw new Error(`Compact shell frame unexpectedly showed '${hidden}':\n${compactFrame}`);
  }
}

console.log("OpenTUI shell smoke PASS");
