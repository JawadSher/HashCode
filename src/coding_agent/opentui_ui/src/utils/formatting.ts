/**
 * Pure, safe display formatting for conversation content.
 *
 * This module turns assistant text into simple display segments (paragraphs,
 * inline code, emphasis, lists, fenced code blocks). It never interprets HTML,
 * Markdown links, shell commands, or any executable markup: all content stays
 * plain display data that is rendered as text nodes by OpenTUI components.
 */

export type InlineSegment =
  | { type: "text"; text: string }
  | { type: "code"; text: string }
  | { type: "strong"; text: string };

export type ParagraphBlock = {
  type: "paragraph";
  segments: InlineSegment[];
};

export type HeadingBlock = {
  type: "heading";
  level: 1 | 2 | 3 | 4 | 5 | 6;
  segments: InlineSegment[];
};

export type ListBlock = {
  type: "list";
  ordered: boolean;
  start: number;
  items: InlineSegment[][];
};

export type CodeBlock = {
  type: "code";
  language: string;
  text: string;
};

export type FormattedBlock =
  | ParagraphBlock
  | HeadingBlock
  | ListBlock
  | CodeBlock;

export type ToolMessageParts = {
  title: string;
  detail: string;
};

const FENCE_PATTERN = /^\s*```(.*)$/;
const HEADING_PATTERN = /^\s*(#{1,6})\s+(.+?)\s*$/;
const UNORDERED_LIST_PATTERN = /^\s*[-*+]\s+(.+)$/;
const ORDERED_LIST_PATTERN = /^\s*(\d+)[.)]\s+(.+)$/;

function normalizeNewlines(input: string): string {
  return input.replace(/\r\n?/g, "\n");
}

function appendInlineSegments(
  target: InlineSegment[],
  addition: InlineSegment[],
): void {
  for (const segment of addition) {
    const last = target[target.length - 1];
    if (segment.type === "text" && last?.type === "text") {
      target[target.length - 1] = {
        type: "text",
        text: last.text + segment.text,
      };
    } else {
      target.push(segment);
    }
  }
}

/**
 * Parses emphasis (`**strong**`) and inline code (`` `code` ``) into display
 * segments. Unmatched markers and all other markup remain literal text.
 */
export function parseInlineFormatting(input: string): InlineSegment[] {
  const segments: InlineSegment[] = [];
  let plain = "";
  let index = 0;

  const flushPlain = () => {
    if (plain) {
      appendInlineSegments(segments, [{ type: "text", text: plain }]);
      plain = "";
    }
  };

  while (index < input.length) {
    if (input[index] === "`") {
      const closing = input.indexOf("`", index + 1);
      if (closing > index + 1) {
        flushPlain();
        segments.push({
          type: "code",
          text: input.slice(index + 1, closing),
        });
        index = closing + 1;
        continue;
      }
    }

    if (input.startsWith("**", index)) {
      const closing = input.indexOf("**", index + 2);
      if (closing > index + 2) {
        flushPlain();
        segments.push({
          type: "strong",
          text: input.slice(index + 2, closing),
        });
        index = closing + 2;
        continue;
      }
    }

    plain += input[index];
    index += 1;
  }

  flushPlain();
  return segments;
}

/**
 * Parses assistant text into display blocks without running a full Markdown
 * parser or creating rich/unsafe markup.
 */
export function parseFormattedContent(input: string): FormattedBlock[] {
  const source = normalizeNewlines(input);
  if (!source.trim()) return [];

  const blocks: FormattedBlock[] = [];
  const trimmedSource = source.endsWith("\n") ? source.slice(0, -1) : source;
  const lines = trimmedSource.split("\n");
  let paragraphLines: string[] = [];
  let list: ListBlock | null = null;
  let code: { language: string; lines: string[] } | null = null;

  const flushParagraph = () => {
    if (paragraphLines.length === 0) return;
    const text = paragraphLines.join(" ").trim();
    paragraphLines = [];
    if (!text) return;
    blocks.push({ type: "paragraph", segments: parseInlineFormatting(text) });
  };

  const flushList = () => {
    if (list === null) return;
    blocks.push(list);
    list = null;
  };

  const flushCode = () => {
    if (code === null) return;
    blocks.push({
      type: "code",
      language: code.language,
      text: code.lines.join("\n"),
    });
    code = null;
  };

  for (const line of lines) {
    if (code !== null) {
      if (/^\s*```\s*$/.test(line)) {
        flushCode();
      } else {
        code.lines.push(line);
      }
      continue;
    }

    if (!line.trim()) {
      flushParagraph();
      flushList();
      continue;
    }

    const fence = FENCE_PATTERN.exec(line);
    if (fence) {
      flushParagraph();
      flushList();
      const info = fence[1].trim();
      code = {
        language: info ? info.split(/\s+/)[0] : "",
        lines: [],
      };
      continue;
    }

    const heading = HEADING_PATTERN.exec(line);
    if (heading) {
      flushParagraph();
      flushList();
      blocks.push({
        type: "heading",
        level: heading[1].length as HeadingBlock["level"],
        segments: parseInlineFormatting(heading[2].trim()),
      });
      continue;
    }

    const unordered = UNORDERED_LIST_PATTERN.exec(line);
    if (unordered) {
      flushParagraph();
      if (list !== null && list.ordered) flushList();
      if (list === null) list = { type: "list", ordered: false, start: 1, items: [] };
      list.items.push(parseInlineFormatting(unordered[1].trim()));
      continue;
    }

    const ordered = ORDERED_LIST_PATTERN.exec(line);
    if (ordered) {
      flushParagraph();
      if (list !== null && !list.ordered) flushList();
      if (list === null) {
        list = {
          type: "list",
          ordered: true,
          start: Number.parseInt(ordered[1], 10),
          items: [],
        };
      }
      list.items.push(parseInlineFormatting(ordered[2].trim()));
      continue;
    }

    if (list !== null && /^\s+\S/.test(line)) {
      const item = list.items[list.items.length - 1];
      if (item) {
        appendInlineSegments(item, [
          { type: "text", text: " " },
          ...parseInlineFormatting(line.trim()),
        ]);
        continue;
      }
    }

    flushList();
    paragraphLines.push(line.trim());
  }

  flushCode();
  flushList();
  flushParagraph();
  return blocks;
}

/** Splits a tool message into its title line and remaining detail lines. */
export function splitToolMessage(text: string): ToolMessageParts {
  const lines = normalizeNewlines(text).split("\n");
  return {
    title: lines[0] ?? "",
    detail: lines.slice(1).join("\n"),
  };
}
