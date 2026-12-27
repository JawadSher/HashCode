import type { ReactNode } from "react";
import {
  parseFormattedContent,
  type FormattedBlock,
  type InlineSegment,
} from "../../utils/formatting";
import type { ThemeTokens } from "../../themes/tokens";
import type { MessageViewProps } from "./types";

export const ASSISTANT_MESSAGE_LABEL = "HashCode";
export const STREAMING_CURSOR = "▌";

function renderInlineSegments(
  segments: InlineSegment[],
  tokens: ThemeTokens,
): ReactNode[] {
  return segments.map((segment, index) => {
    if (segment.type === "code") {
      return (
        <span key={index} fg={tokens.info}>
          {`\`${segment.text}\``}
        </span>
      );
    }
    if (segment.type === "strong") {
      return <strong key={index}>{segment.text}</strong>;
    }
    return <span key={index}>{segment.text}</span>;
  });
}

function renderStreamingCursor(tokens: ThemeTokens): ReactNode {
  return (
    <span key="streaming-cursor" fg={tokens.accent}>
      {STREAMING_CURSOR}
    </span>
  );
}

function renderBlock(
  block: FormattedBlock,
  index: number,
  tokens: ThemeTokens,
  showCursor: boolean,
): ReactNode {
  const marginTop = index === 0 ? 0 : 1;

  switch (block.type) {
    case "paragraph":
      return (
        <text
          key={`block-${index}`}
          fg={tokens.text}
          wrapMode="word"
          marginTop={marginTop}
        >
          {renderInlineSegments(block.segments, tokens)}
          {showCursor ? renderStreamingCursor(tokens) : null}
        </text>
      );

    case "heading":
      return (
        <text
          key={`block-${index}`}
          fg={tokens.primary}
          wrapMode="word"
          marginTop={marginTop}
        >
          <strong>{renderInlineSegments(block.segments, tokens)}</strong>
          {showCursor ? renderStreamingCursor(tokens) : null}
        </text>
      );

    case "list":
      return (
        <box
          key={`block-${index}`}
          flexDirection="column"
          flexShrink={0}
          marginTop={marginTop}
          paddingLeft={1}
        >
          {block.items.map((item, itemIndex) => {
            const marker = block.ordered
              ? `${block.start + itemIndex}. `
              : "• ";
            const isLastItem = itemIndex === block.items.length - 1;
            return (
              <text
                key={`item-${itemIndex}`}
                fg={tokens.text}
                wrapMode="word"
              >
                <span fg={tokens.muted}>{marker}</span>
                {renderInlineSegments(item, tokens)}
                {showCursor && isLastItem
                  ? renderStreamingCursor(tokens)
                  : null}
              </text>
            );
          })}
        </box>
      );

    case "code":
      return (
        <box
          key={`block-${index}`}
          flexDirection="column"
          flexShrink={0}
          marginTop={marginTop}
          paddingLeft={1}
          paddingRight={1}
          border={["left"]}
          borderColor={tokens.panelBorder}
          backgroundColor={tokens.panel}
        >
          {block.language ? (
            <text fg={tokens.muted} wrapMode="word">
              {block.language}
            </text>
          ) : null}
          <text fg={tokens.text} wrapMode="char">
            {block.text}
            {showCursor ? STREAMING_CURSOR : ""}
          </text>
        </box>
      );
  }
}

export function AssistantMessage({ message, tokens }: MessageViewProps) {
  const blocks = parseFormattedContent(message.text);
  const streaming = Boolean(message.streaming);

  return (
    <box
      id={`message-${message.id}`}
      flexDirection="column"
      flexShrink={0}
      marginBottom={1}
    >
      <text fg={tokens.assistant} wrapMode="none" truncate>
        <strong>{ASSISTANT_MESSAGE_LABEL}</strong>
        {streaming ? (
          <span fg={tokens.accent}>{` · streaming ${STREAMING_CURSOR}`}</span>
        ) : null}
      </text>
      {blocks.length === 0 ? (
        <text fg={tokens.muted} wrapMode="word">
          {streaming ? "Waiting for response…" : "No response content."}
        </text>
      ) : (
        blocks.map((block, index) =>
          renderBlock(
            block,
            index,
            tokens,
            streaming && index === blocks.length - 1,
          ),
        )
      )}
    </box>
  );
}
