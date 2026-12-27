/**
 * Headless smoke check for the installed OpenTUI 0.9.19 renderer.
 *
 * Run with a supported runtime, e.g.:
 *   bun scripts/smoke-renderer.tsx
 *
 * Uses the official in-memory test renderer so it compiles and renders a real
 * native frame without taking over the host terminal or requiring a TTY.
 */
import { testRender } from "@opentui/react/test-utils";
import { DEFAULT_THEME_NAME, getThemeTokens } from "../src/themes";

function SmokeApp() {
  const tokens = getThemeTokens(DEFAULT_THEME_NAME);
  return (
    <box flexDirection="column" width="100%" height="100%">
      <text fg={tokens.text}>HashCode OpenTUI renderer smoke</text>
      <text fg={tokens.accent}>ready</text>
    </box>
  );
}

const setup = await testRender(<SmokeApp />, { width: 60, height: 6 });
try {
  await setup.renderOnce();
  const frame = setup.captureCharFrame();
  if (
    !frame.includes("HashCode OpenTUI renderer smoke") ||
    !frame.includes("ready")
  ) {
    throw new Error(`Smoke frame did not contain expected text:\n${frame}`);
  }
  console.log("OpenTUI renderer smoke PASS");
  console.log(frame.trimEnd());
} finally {
  await setup.dispose();
}
