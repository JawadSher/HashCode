/**
 * Headless renderer smoke test for the TASK-021 message composer.
 *
 * Exercises the real OpenTUI textarea and key dispatch path:
 *   bun scripts/smoke-composer.tsx
 */
import { act, useEffect, useState } from "react";
import { testRender } from "@opentui/react/test-utils";
import { Composer } from "../src/components/Composer";
import { ThemeProvider } from "../src/themes";

type HarnessProps = {
  onSubmit: (text: string) => void;
  onCancel: () => void;
  onCommandPalette: () => void;
  onReady?: (setBusy: (busy: boolean) => void) => void;
};

function Harness({
  onSubmit,
  onCancel,
  onCommandPalette,
  onReady,
}: HarnessProps) {
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    onReady?.(setBusy);
  }, [onReady]);
  return (
    <ThemeProvider>
      <Composer
        onSubmit={onSubmit}
        onCancel={onCancel}
        onCommandPalette={onCommandPalette}
        busy={busy}
      />
    </ThemeProvider>
  );
}

function assert(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message);
}

function expectEqual<T>(actual: T, expected: T, message: string): void {
  if (actual !== expected) {
    throw new Error(`${message} (expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)})`);
  }
}

const submitted: string[] = [];
let cancels = 0;
let paletteOpens = 0;
let setBusyExternal: (busy: boolean) => void = () => {};

const setup = await testRender(
  <Harness
    onSubmit={(text) => submitted.push(text)}
    onCancel={() => {
      cancels += 1;
    }}
    onCommandPalette={() => {
      paletteOpens += 1;
    }}
    onReady={(setter) => {
      setBusyExternal = setter;
    }}
  />,
  { width: 90, height: 24, kittyKeyboard: true },
);

try {
  await setup.renderOnce();

  // Typing and Enter submit, trimming edges and clearing the draft.
  await act(async () => {
    await setup.mockInput.typeText("  hello composer  ");
  });
  await setup.renderOnce();
  let frame = setup.captureCharFrame();
  assert(frame.includes("hello composer"), `typed draft not rendered:\n${frame}`);

  await act(async () => {
    setup.mockInput.pressEnter();
  });
  await setup.renderOnce();
  expectEqual(submitted.length, 1, "Enter should submit once");
  expectEqual(submitted[0], "hello composer", "Enter should submit trimmed text");
  frame = setup.captureCharFrame();
  assert(!frame.includes("hello composer"), `draft was not cleared:\n${frame}`);

  // Blank submission is ignored and does not call onSubmit.
  await act(async () => {
    setup.mockInput.pressEnter();
  });
  await setup.renderOnce();
  expectEqual(submitted.length, 1, "blank Enter must be ignored");

  // Shift+Enter inserts a newline instead of submitting.
  await act(async () => {
    await setup.mockInput.typeText("line one");
    setup.mockInput.pressKey("\r", { shift: true });
    await setup.mockInput.typeText("line two");
  });
  await setup.renderOnce();
  expectEqual(submitted.length, 1, "Shift+Enter must not submit");
  await act(async () => {
    setup.mockInput.pressEnter();
  });
  await setup.renderOnce();
  expectEqual(submitted.length, 2, "Shift+Enter multiline submit count");
  expectEqual(
    submitted[1],
    "line one\nline two",
    "Shift+Enter multiline submit text",
  );

  // Esc clears the draft and invokes onCancel.
  await act(async () => {
    await setup.mockInput.typeText("temporary");
    setup.mockInput.pressEscape();
  });
  await setup.renderOnce();
  expectEqual(cancels, 1, "Esc should invoke onCancel once");
  frame = setup.captureCharFrame();
  assert(!frame.includes("temporary"), `Esc did not clear draft:\n${frame}`);

  // Ctrl+P triggers the command palette placeholder.
  await act(async () => {
    setup.mockInput.pressKey("p", { ctrl: true });
  });
  await setup.renderOnce();
  expectEqual(paletteOpens, 1, "Ctrl+P should invoke onCommandPalette once");

  // Busy state preserves the draft and blocks submission; once idle the same
  // draft submits without loss.
  await act(async () => {
    await setup.mockInput.typeText("keep me");
    setBusyExternal(true);
  });
  await setup.renderOnce();
  frame = setup.captureCharFrame();
  assert(frame.includes("draft preserved"), `busy notice missing:\n${frame}`);
  await act(async () => {
    setup.mockInput.pressEnter();
  });
  await setup.renderOnce();
  expectEqual(submitted.length, 2, "busy Enter must not submit");
  frame = setup.captureCharFrame();
  assert(frame.includes("keep me"), `busy draft lost:\n${frame}`);

  await act(async () => {
    setBusyExternal(false);
  });
  await act(async () => {
    setup.mockInput.pressEnter();
  });
  await setup.renderOnce();
  expectEqual(submitted.length, 3, "draft should submit after idle");
  expectEqual(submitted[2], "keep me", "preserved draft text");

  // Multiline growth stays bounded (max 6 rows in a tall terminal).
  await act(async () => {
    await setup.mockInput.typeText("1\n2\n3\n4\n5\n6\n7\n8\n9");
  });
  await setup.renderOnce();
  frame = setup.captureCharFrame();
  assert(
    frame.includes("│ 4") && frame.includes("│ 9"),
    `bounded multiline tail not rendered:\n${frame}`,
  );
  const overwide = frame.split("\n").find((line) => line.length > 90);
  assert(overwide === undefined, `frame exceeded 90 columns:\n${frame}`);

  // Narrow terminal: still renders and shows a short hint.
  await act(async () => {
    await setup.resize(40, 14);
  });
  await setup.renderOnce();
  frame = setup.captureCharFrame();
  assert(frame.includes("Enter send"), `narrow hint missing:\n${frame}`);
  const narrowOverflow = frame.split("\n").find((line) => line.length > 40);
  assert(narrowOverflow === undefined, `narrow frame exceeded 40 columns:\n${frame}`);

  // Ctrl+C must not be swallowed by the composer: it must not submit, cancel,
  // or clear the draft. (The test renderer handles Ctrl+C as an app-level
  // exit after dispatch, so this check is last and does not capture a frame.)
  await act(async () => {
    await setup.mockInput.typeText("ctrl c draft");
    setup.mockInput.pressCtrlC();
  });
  expectEqual(submitted.length, 3, "Ctrl+C must not submit");
  expectEqual(cancels, 1, "Ctrl+C must not trigger composer cancel");
} finally {
  await setup.dispose();
}

console.log("OpenTUI composer smoke PASS");
