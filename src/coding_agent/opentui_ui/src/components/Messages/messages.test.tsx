import { describe, expect, it } from "vitest";
import type { Message } from "../../state";
import { getThemeTokens } from "../../themes";
import { collectText, findAll, findById, requireElement } from "../../test-utils/tree";
import {
  ASSISTANT_MESSAGE_LABEL,
  AssistantMessage,
  STREAMING_CURSOR,
} from "./AssistantMessage";
import { ERROR_MESSAGE_LABEL, ErrorMessage } from "./ErrorMessage";
import {
  FINAL_REPORT_FAILURE_STATUS,
  FINAL_REPORT_LABEL,
  FINAL_REPORT_SUCCESS_STATUS,
  FinalReportMessage,
} from "./FinalReportMessage";
import { MessageItem } from "./MessageItem";
import { TOOL_MESSAGE_LABEL, ToolMessage } from "./ToolMessage";
import { USER_MESSAGE_LABEL, UserMessage } from "./UserMessage";

const tokens = getThemeTokens("opencode");

function message(overrides: Partial<Message> & Pick<Message, "id" | "role">): Message {
  return { text: "", ...overrides };
}

describe("UserMessage", () => {
  it("renders a user rail with the message text", () => {
    const tree = requireElement(
      UserMessage({
        message: message({ id: "u1", role: "user", text: "Fix the parser" }),
        tokens,
      }),
    );
    const text = collectText(tree);

    expect(findById(tree, "message-u1")).toBeDefined();
    expect(text).toContain(USER_MESSAGE_LABEL);
    expect(text).toContain("Fix the parser");
    expect(tree.props.borderColor).toBe(tokens.user);
    expect(tree.props.border).toEqual(["left"]);
  });
});

describe("AssistantMessage", () => {
  it("renders safe markdown-like formatting for paragraphs, lists, and code", () => {
    const tree = requireElement(
      AssistantMessage({
        message: message({
          id: "a1",
          role: "assistant",
          text:
            "# Summary\n\nRun **tests** and `build`.\n\n" +
            "- fast\n- safe\n\n```ts\nconst x = 1;\n```",
        }),
        tokens,
      }),
    );
    const text = collectText(tree);

    expect(text).toContain(ASSISTANT_MESSAGE_LABEL);
    expect(text).toContain("Summary");
    expect(text).toContain("Run tests and `build`.");
    expect(text).toContain("• fast");
    expect(text).toContain("• safe");
    expect(text).toContain("ts");
    expect(text).toContain("const x = 1;");

    const codeNodes = findAll(
      tree,
      (element) => element.props.wrapMode === "char",
    );
    expect(codeNodes).toHaveLength(1);
    expect(collectText(codeNodes[0])).toBe("const x = 1;");
  });

  it("shows streaming status and a cursor only while streaming", () => {
    const streaming = requireElement(
      AssistantMessage({
        message: message({
          id: "a1",
          role: "assistant",
          text: "Hello",
          streaming: true,
        }),
        tokens,
      }),
    );
    expect(collectText(streaming)).toContain("streaming");
    expect(collectText(streaming)).toContain(STREAMING_CURSOR);

    const complete = requireElement(
      AssistantMessage({
        message: message({
          id: "a1",
          role: "assistant",
          text: "Hello",
          streaming: false,
        }),
        tokens,
      }),
    );
    expect(collectText(complete)).toContain("Hello");
    expect(collectText(complete)).not.toContain("streaming");
    expect(collectText(complete)).not.toContain(STREAMING_CURSOR);
  });

  it("handles empty streaming and completed messages", () => {
    const waiting = requireElement(
      AssistantMessage({
        message: message({
          id: "a1",
          role: "assistant",
          streaming: true,
        }),
        tokens,
      }),
    );
    expect(collectText(waiting)).toContain("Waiting for response…");
    expect(collectText(waiting)).toContain(STREAMING_CURSOR);

    const empty = requireElement(
      AssistantMessage({
        message: message({ id: "a2", role: "assistant", streaming: false }),
        tokens,
      }),
    );
    expect(collectText(empty)).toContain("No response content.");
  });

  it("keeps long prose and code intact with safe wrap modes", () => {
    const longWord = "x".repeat(220);
    const longCode = "const value = " + "y".repeat(220) + ";";
    const tree = requireElement(
      AssistantMessage({
        message: message({
          id: "a3",
          role: "assistant",
          text: `${longWord}\n\n\`\`\`js\n${longCode}\n\`\`\``,
        }),
        tokens,
      }),
    );

    expect(collectText(tree)).toContain(longWord);
    expect(collectText(tree)).toContain(longCode);
    expect(
      findAll(tree, (element) => element.props.wrapMode === "char"),
    ).toHaveLength(1);
    expect(
      findAll(tree, (element) => element.props.wrapMode === "word").length,
    ).toBeGreaterThan(0);
  });
});

describe("ErrorMessage", () => {
  it("renders an error rail with the message", () => {
    const tree = requireElement(
      ErrorMessage({
        message: message({ id: "e1", role: "error", text: "Tool failed" }),
        tokens,
      }),
    );

    expect(collectText(tree)).toContain(ERROR_MESSAGE_LABEL);
    expect(collectText(tree)).toContain("Tool failed");
    expect(tree.props.borderColor).toBe(tokens.error);
  });

  it("falls back to a clear message when error text is empty", () => {
    const tree = requireElement(
      ErrorMessage({
        message: message({ id: "e2", role: "error" }),
        tokens,
      }),
    );
    expect(collectText(tree)).toContain("Unknown error");
  });
});

describe("ToolMessage", () => {
  it("renders tool title and detail lines", () => {
    const tree = requireElement(
      ToolMessage({
        message: message({
          id: "t1",
          role: "tool",
          text: "read_file: src/app.ts\nreads src/app.ts",
        }),
        tokens,
      }),
    );
    const text = collectText(tree);

    expect(text).toContain(TOOL_MESSAGE_LABEL);
    expect(text).toContain("read_file: src/app.ts");
    expect(text).toContain("reads src/app.ts");
    expect(tree.props.borderColor).toBe(tokens.tool);
  });
});

describe("FinalReportMessage", () => {
  it("renders a successful report with summary and details", () => {
    const tree = requireElement(
      FinalReportMessage({
        message: message({
          id: "r1",
          role: "final_report",
          text: "Implemented the parser",
          details: "All checks passed",
          success: true,
        }),
        tokens,
      }),
    );
    const text = collectText(tree);

    expect(text).toContain(FINAL_REPORT_LABEL);
    expect(text).toContain(FINAL_REPORT_SUCCESS_STATUS);
    expect(text).toContain("Implemented the parser");
    expect(text).toContain("All checks passed");
    expect(tree.props.borderColor).toBe(tokens.success);
  });

  it("renders a failed report without optional details", () => {
    const tree = requireElement(
      FinalReportMessage({
        message: message({
          id: "r2",
          role: "final_report",
          text: "Could not finish",
          success: false,
        }),
        tokens,
      }),
    );
    const text = collectText(tree);

    expect(text).toContain(FINAL_REPORT_FAILURE_STATUS);
    expect(text).toContain("Could not finish");
    expect(tree.props.borderColor).toBe(tokens.error);
  });
});

describe("MessageItem", () => {
  it("dispatches every message role to its dedicated component", () => {
    const roleMessages: Message[] = [
      message({ id: "u1", role: "user", text: "user-body" }),
      message({ id: "a1", role: "assistant", text: "assistant-body" }),
      message({ id: "t1", role: "tool", text: "tool-body" }),
      message({ id: "e1", role: "error", text: "error-body" }),
      message({
        id: "r1",
        role: "final_report",
        text: "report-body",
        success: true,
      }),
    ];

    for (const item of roleMessages) {
      const tree = requireElement(MessageItem({ message: item, tokens }));
      expect(findById(tree, `message-${item.id}`)).toBeDefined();
      expect(collectText(tree)).toContain(item.text);
    }
  });
});
