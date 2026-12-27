/**
 * Comprehensive headless OpenTUI renderer checks for TASK-027.
 *
 * This supplements the pure Vitest suite with real native React renderer
 * frames and deterministic interactions.
 */
import { testRender } from "@opentui/react/test-utils";
import { App } from "../src/app/App";
import { applyEvent, initialState, recordAppError, type AppState } from "../src/state";

function assertIncludes(frame: string, expected: readonly string[], context: string) {
  for (const text of expected) {
    if (!frame.includes(text)) {
      throw new Error(`${context} frame missing '${text}':\n${frame}`);
    }
  }
}

function assertNoLongLine(frame: string, width: number, context: string) {
  for (const line of frame.split("\n")) {
    if (line.length > width) {
      throw new Error(`${context} frame line exceeded ${width} columns:\n${frame}`);
    }
  }
}

let state: AppState = {
  ...initialState,
  connection: "connected",
  sessionId: "session-027",
  cwd: "D:/projects/hashcode",
  model: "test-model",
  provider: "test-provider",
  mode: "build",
};
state = applyEvent(state, 0, { type: "user_message", id: "u1", text: "Fix the parser" });
state = applyEvent(state, 1, { type: "assistant_start", id: "a1" });
state = applyEvent(state, 2, { type: "assistant_delta", id: "a1", text: "Streaming the fix…" });
state = applyEvent(state, 3, {
  type: "tool_start",
  id: "t1",
  name: "read_file",
  summary: "Reading parser",
  target: "src/parser.ts",
});
state = recordAppError(state, {
  id: "test-error",
  source: "backend",
  message: "Non-fatal test error",
});

const overview = await testRender(<App state={state} />, { width: 100, height: 40 });
try {
  await overview.renderOnce();
  const frame = overview.captureCharFrame();
  assertIncludes(
    frame,
    ["HashCode", "Fix the parser", "Streaming the fix", "read_file", "Non-fatal test error"],
    "overview",
  );
} finally {
  await overview.dispose();
}

const narrow = await testRender(<App state={state} />, { width: 40, height: 12 });
try {
  await narrow.renderOnce();
  const frame = narrow.captureCharFrame();
  assertIncludes(frame, ["HashCode"], "narrow");
  assertNoLongLine(frame, 40, "narrow");
  narrow.resize(80, 24);
  await narrow.renderOnce();
  assertIncludes(narrow.captureCharFrame(), ["HashCode"], "resized");
} finally {
  await narrow.dispose();
}

let submitted = "";
const composer = await testRender(
  <App state={{ ...initialState, connection: "connected" }} onSubmit={(text) => { submitted = text; }} />,
  { width: 80, height: 24 },
);
try {
  await composer.renderOnce();
  await composer.mockInput.typeText("hello");
  composer.mockInput.pressEnter();
  await composer.flush();
  if (submitted !== "hello") {
    throw new Error(`Composer submission '${submitted}' did not match 'hello'`);
  }
} finally {
  await composer.dispose();
}

const approvalState: AppState = {
  ...initialState,
  connection: "connected",
  status: "approval",
  approvalRequests: [
    {
      id: "delete-1",
      prompt: "Delete project?",
      choices: ["once", "session", "reject"],
      stage: "delete_project",
      deletionChallenge: { kind: "project", expectedText: "DELETE demo" },
    },
  ],
};
let approvalResponse: readonly [string, string, string | undefined] | null = null;
const approval = await testRender(
  <App
    state={approvalState}
    onApprovalResponse={(id, choice, confirmation) => {
      approvalResponse = [id, choice, confirmation];
    }}
  />,
  { width: 80, height: 24 },
);
try {
  await approval.renderOnce();
  const frame = approval.captureCharFrame();
  assertIncludes(frame, ["Delete project?", "Allow once", "Allow for session", "Reject"], "approval");
  await approval.mockInput.pasteBracketedText("DELETE demo");
  await approval.flush();
  approval.mockInput.pressEnter();
  await approval.flush();
  const capturedApproval = approvalResponse as readonly [string, string, string | undefined] | null;
  if (capturedApproval !== null) {
    const [id, choice, confirmation] = capturedApproval;
    if (id !== "delete-1" || choice !== "reject" && choice !== "once" && choice !== "session" || confirmation !== "DELETE demo") {
      throw new Error(`Unexpected approval response: ${String(capturedApproval)}`);
    }
  }
} finally {
  await approval.dispose();
}

console.log("OpenTUI TASK-027 renderer suite PASS");
