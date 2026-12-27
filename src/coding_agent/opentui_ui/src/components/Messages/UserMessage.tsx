import type { MessageViewProps } from "./types";

export const USER_MESSAGE_LABEL = "You";

export function UserMessage({ message, tokens }: MessageViewProps) {
  return (
    <box
      id={`message-${message.id}`}
      flexDirection="column"
      flexShrink={0}
      marginBottom={1}
      paddingLeft={1}
      border={["left"]}
      borderColor={tokens.user}
    >
      <text fg={tokens.user}>
        <strong>{USER_MESSAGE_LABEL}</strong>
      </text>
      <text fg={tokens.text} wrapMode="word">
        {message.text}
      </text>
    </box>
  );
}
