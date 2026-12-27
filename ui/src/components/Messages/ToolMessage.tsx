import { splitToolMessage } from "../../utils/formatting";
import type { MessageViewProps } from "./types";

export const TOOL_MESSAGE_LABEL = "Tool";

export function ToolMessage({ message, tokens }: MessageViewProps) {
  const { title, detail } = splitToolMessage(message.text);

  return (
    <box
      id={`message-${message.id}`}
      flexDirection="column"
      flexShrink={0}
      marginBottom={1}
      paddingLeft={1}
      border={["left"]}
      borderColor={tokens.tool}
    >
      <text fg={tokens.tool}>
        <strong>{TOOL_MESSAGE_LABEL}</strong>
      </text>
      {title ? (
        <text fg={tokens.secondary} wrapMode="word">
          {title}
        </text>
      ) : null}
      {detail ? (
        <text fg={tokens.muted} wrapMode="word">
          {detail}
        </text>
      ) : null}
    </box>
  );
}
