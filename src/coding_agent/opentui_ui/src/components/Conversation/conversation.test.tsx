import { isValidElement, type ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { resolveResponsiveLayout } from "../../app/layout";
import { applyEvent, initialState, type AppState } from "../../state";
import { getThemeTokens } from "../../themes";
import {
  collectText,
  findAll,
  findById,
  requireElement,
} from "../../test-utils/tree";
import { WELCOME_HINT, WELCOME_PROMPT } from "../Welcome";
import {
  CONVERSATION_ID,
  CONVERSATION_SCROLL_ID,
  ConversationView,
} from "./Conversation";

const tokens = getThemeTokens("opencode");
const wideLayout = resolveResponsiveLayout(100, 30);

function renderConversation(
  state: AppState,
  layout = wideLayout,
) {
  return requireElement(
    ConversationView({ state, tokens, layout }),
  );
}

function messageKeys(children: ReactNode): string[] {
  const list = Array.isArray(children) ? children : [children];
  return list
    .filter((child): child is ReturnType<typeof requireElement> =>
      isValidElement(child),
    )
    .map((child) => String(child.key ?? ""));
}

describe("ConversationView", () => {
  it("renders sticky bottom scroll configuration and follow affordance", () => {
    const state = applyEvent(initialState, 0, {
      type: "user_message",
      id: "u1",
      text: "hello",
    });
    const tree = (
      <ConversationView
        state={state}
        tokens={tokens}
        layout={wideLayout}
        following={false}
      />
    );
    const scroll = findById(tree, CONVERSATION_SCROLL_ID);
    expect(scroll?.props.stickyScroll).toBe(true);
    expect(scroll?.props.stickyStart).toBe("bottom");
    expect(collectText(tree)).toContain("press End to follow");
  });
  it("renders the welcome empty state when there are no messages", () => {
    const state: AppState = {
      ...initialState,
      cwd: "D:/projects/demo",
    };
    const tree = renderConversation(state);
    const text = collectText(tree);

    expect(findById(tree, CONVERSATION_ID)).toBeDefined();
    expect(findById(tree, CONVERSATION_SCROLL_ID)).toBeUndefined();
    expect(findById(tree, "welcome")).toBeDefined();
    expect(text).toContain(WELCOME_PROMPT);
    expect(text).toContain(WELCOME_HINT);
    expect(text).toContain("D:/projects/demo");
  });

  it("renders all message variants from state inside a vertical scrollbox", () => {
    const state: AppState = {
      ...initialState,
      messages: [
        { id: "u1", role: "user", text: "Please fix the parser" },
        {
          id: "a1",
          role: "assistant",
          text: "Working on it.\n\n```ts\nconst ok = true;\n```",
          streaming: false,
        },
        { id: "t1", role: "tool", text: "read_file: src/parser.py\nparsed file" },
        { id: "e1", role: "error", text: "Command failed" },
        {
          id: "r1",
          role: "final_report",
          text: "Parser fixed",
          details: "All tests pass",
          success: true,
        },
      ],
    };

    const tree = renderConversation(state);
    const text = collectText(tree);
    const scrollbox = findById(tree, CONVERSATION_SCROLL_ID);

    expect(scrollbox).toBeDefined();
    expect(scrollbox?.props.scrollY).toBe(true);
    expect(scrollbox?.props.scrollX).toBe(false);
    expect(messageKeys(scrollbox?.props.children)).toEqual([
      "u1",
      "a1",
      "t1",
      "e1",
      "r1",
    ]);

    for (const id of ["u1", "a1", "t1", "e1", "r1"]) {
      expect(findById(tree, `message-${id}`)).toBeDefined();
    }
    expect(text).toContain("Please fix the parser");
    expect(text).toContain("Working on it.");
    expect(text).toContain("const ok = true;");
    expect(text).toContain("read_file: src/parser.py");
    expect(text).toContain("Command failed");
    expect(text).toContain("Final report");
    expect(text).toContain("Parser fixed");
    expect(text).toContain("All tests pass");
  });

  it("updates a streaming assistant message in place without duplicates", () => {
    let state = applyEvent(initialState, 0, {
      type: "user_message",
      id: "u1",
      text: "Hello",
    });
    state = applyEvent(state, 1, { type: "assistant_start", id: "a1" });
    state = applyEvent(state, 2, {
      type: "assistant_delta",
      id: "a1",
      text: "Hello",
    });

    const firstTree = renderConversation(state);
    const firstScroll = findById(firstTree, CONVERSATION_SCROLL_ID);
    expect(messageKeys(firstScroll?.props.children)).toEqual(["u1", "a1"]);
    expect(findAll(firstTree, (el) => el.props.id === "message-a1")).toHaveLength(1);
    expect(collectText(firstTree)).toContain("streaming");

    state = applyEvent(state, 3, {
      type: "assistant_delta",
      id: "a1",
      text: " world",
    });
    const secondTree = renderConversation(state);
    const secondScroll = findById(secondTree, CONVERSATION_SCROLL_ID);
    const secondText = collectText(secondTree);

    expect(messageKeys(secondScroll?.props.children)).toEqual(["u1", "a1"]);
    expect(findAll(secondTree, (el) => el.props.id === "message-a1")).toHaveLength(1);
    expect(secondText).toContain("Hello world");
    expect(secondText).not.toContain("HelloHello");

    state = applyEvent(state, 4, { type: "assistant_end", id: "a1" });
    state = applyEvent(state, 5, {
      type: "final_report",
      id: "r1",
      summary: "Task complete",
      details: "Verified locally",
      success: true,
    });
    const finalTree = renderConversation(state);
    const finalScroll = findById(finalTree, CONVERSATION_SCROLL_ID);
    const finalText = collectText(finalTree);

    expect(messageKeys(finalScroll?.props.children)).toEqual([
      "u1",
      "a1",
      "r1",
    ]);
    expect(findAll(finalTree, (el) => el.props.id === "message-a1")).toHaveLength(1);
    expect(finalText).not.toContain("streaming");
    expect(finalText).toContain("Final report");
    expect(finalText).toContain("Task complete");
    expect(finalText).toContain("Verified locally");
  });

  it("wraps long content safely in compact narrow layouts", () => {
    const layout = resolveResponsiveLayout(40, 12);
    const longSentence = "long-token-" + "a".repeat(200);
    const longCode = "const veryLongValue = '" + "b".repeat(200) + "';";
    const state: AppState = {
      ...initialState,
      messages: [
        { id: "a1", role: "assistant", text: longSentence },
        {
          id: "a2",
          role: "assistant",
          text: `\`\`\`ts\n${longCode}\n\`\`\``,
        },
      ],
    };

    const tree = renderConversation(state, layout);
    const scrollbox = findById(tree, CONVERSATION_SCROLL_ID);
    const text = collectText(tree);

    expect(layout.compact).toBe(true);
    expect(scrollbox?.props.paddingTop).toBe(0);
    expect(scrollbox?.props.paddingRight).toBe(0);
    expect(text).toContain(longSentence);
    expect(text).toContain(longCode);

    const codeNodes = findAll(
      tree,
      (element) => element.props.wrapMode === "char",
    );
    expect(codeNodes).toHaveLength(1);
    expect(collectText(codeNodes[0])).toBe(longCode);
    expect(
      findAll(tree, (element) => element.props.wrapMode === "word").length,
    ).toBeGreaterThan(0);
  });
});
