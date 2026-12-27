import type { MessageViewProps } from "./types";

export const ERROR_MESSAGE_LABEL = "Error";

export function ErrorMessage({ message, tokens }: MessageViewProps) {
  return (
    <box
      id={`message-${message.id}`}
      flexDirection="column"
      flexShrink={0}
      marginBottom={1}
      paddingLeft={1}
      border={["left"]}
      borderColor={tokens.error}
    >
      <text fg={tokens.error}>
        <strong>{ERROR_MESSAGE_LABEL}</strong>
      </text>
      <text fg={tokens.text} wrapMode="word">
        {message.text || "Unknown error"}
      </text>
    </box>
  );
}
