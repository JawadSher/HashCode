import type { Message } from "../../state";
import type { ThemeTokens } from "../../themes/tokens";

export type MessageViewProps = {
  message: Message;
  tokens: ThemeTokens;
};
