import { describe, expect, it } from "vitest";
import {
  parseFormattedContent,
  parseInlineFormatting,
  splitToolMessage,
} from "./formatting";

describe("parseInlineFormatting", () => {
  it("parses inline code and strong emphasis into segments", () => {
    expect(
      parseInlineFormatting("Run **npm test** then open `src/app.ts`."),
    ).toEqual([
      { type: "text", text: "Run " },
      { type: "strong", text: "npm test" },
      { type: "text", text: " then open " },
      { type: "code", text: "src/app.ts" },
      { type: "text", text: "." },
    ]);
  });

  it("keeps unmatched markers and HTML/script-like content as literal text", () => {
    const input = "**open `code <script>alert(1)</script> $(rm -rf /)";
    expect(parseInlineFormatting(input)).toEqual([
      { type: "text", text: input },
    ]);
  });

  it("returns no segments for empty input", () => {
    expect(parseInlineFormatting("")).toEqual([]);
  });
});

describe("parseFormattedContent", () => {
  it("parses paragraphs, headings, inline formatting, and blank-line separation", () => {
    const blocks = parseFormattedContent(
      "# Title\nFirst line\nsecond line.\n\nSecond **bold** and `code`.",
    );

    expect(blocks).toEqual([
      {
        type: "heading",
        level: 1,
        segments: [{ type: "text", text: "Title" }],
      },
      {
        type: "paragraph",
        segments: [{ type: "text", text: "First line second line." }],
      },
      {
        type: "paragraph",
        segments: [
          { type: "text", text: "Second " },
          { type: "strong", text: "bold" },
          { type: "text", text: " and " },
          { type: "code", text: "code" },
          { type: "text", text: "." },
        ],
      },
    ]);
  });

  it("parses unordered and ordered lists, including continuations", () => {
    const blocks = parseFormattedContent(
      "- first item\n  with continuation\n- second `item`\n\n1. one\n2. two",
    );

    expect(blocks).toEqual([
      {
        type: "list",
        ordered: false,
        start: 1,
        items: [
          [{ type: "text", text: "first item with continuation" }],
          [
            { type: "text", text: "second " },
            { type: "code", text: "item" },
          ],
        ],
      },
      {
        type: "list",
        ordered: true,
        start: 1,
        items: [
          [{ type: "text", text: "one" }],
          [{ type: "text", text: "two" }],
        ],
      },
    ]);
  });

  it("preserves fenced code blocks with language and long lines", () => {
    const longLine = "const value = " + "a".repeat(160) + ";";
    const blocks = parseFormattedContent(
      "Before\n```ts\nconst x = 1;\n  indented();\n" +
        longLine +
        "\n```\nAfter",
    );

    expect(blocks).toEqual([
      {
        type: "paragraph",
        segments: [{ type: "text", text: "Before" }],
      },
      {
        type: "code",
        language: "ts",
        text: `const x = 1;\n  indented();\n${longLine}`,
      },
      {
        type: "paragraph",
        segments: [{ type: "text", text: "After" }],
      },
    ]);
  });

  it("treats an unclosed fence as a code block and normalizes CRLF", () => {
    expect(parseFormattedContent("```sh\r\necho hi\r\n")).toEqual([
      { type: "code", language: "sh", text: "echo hi" },
    ]);
  });

  it("returns no blocks for empty or whitespace-only input", () => {
    expect(parseFormattedContent("")).toEqual([]);
    expect(parseFormattedContent("  \n\t\n")).toEqual([]);
  });
});

describe("splitToolMessage", () => {
  it("splits the title line from detail lines", () => {
    expect(splitToolMessage("read_file: src/app.ts\nreads src/app.ts")).toEqual({
      title: "read_file: src/app.ts",
      detail: "reads src/app.ts",
    });
    expect(splitToolMessage("only title")).toEqual({
      title: "only title",
      detail: "",
    });
  });
});
