import type { Message } from "../../state";
import type { ThemeTokens } from "../../themes/tokens";
import { AssistantMessage } from "./AssistantMessage";
import { ErrorMessage } from "./ErrorMessage";
import { FinalReportMessage } from "./FinalReportMessage";
import { ToolMessage } from "./ToolMessage";
import { UserMessage } from "./UserMessage";
import type { MessageViewProps } from "./types";

export type MessageItemProps = {
  message: Message;
  tokens: ThemeTokens;
};

export function MessageItem({ message, tokens }: MessageItemProps) {
  const props: MessageViewProps = { message, tokens };

  switch (message.role) {
    case "user":
      return <UserMessage {...props} />;
    case "assistant":
      return <AssistantMessage {...props} />;
    case "tool":
      return <ToolMessage {...props} />;
    case "error":
      return <ErrorMessage {...props} />;
    case "final_report":
      return <FinalReportMessage {...props} />;
  }
}
