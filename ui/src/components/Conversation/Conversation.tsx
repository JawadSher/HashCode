import type { Ref } from "react";
import type { ScrollBoxRenderable } from "@opentui/core";
import { useTerminalDimensions } from "@opentui/react";
import { resolveResponsiveLayout, type ResponsiveLayout } from "../../app/layout";
import type { AppState } from "../../state";
import { useTheme } from "../../themes";
import type { ThemeTokens } from "../../themes/tokens";
import { WelcomeView } from "../Welcome";
import { MessageItem } from "../Messages";

export const CONVERSATION_ID = "conversation";
export const CONVERSATION_SCROLL_ID = "conversation-scroll";

export type ConversationViewProps = {
  state: AppState;
  tokens: ThemeTokens;
  layout: ResponsiveLayout;
  /**
   * Scrollbox ref hook reserved for TASK-025 auto-follow/scroll restoration.
   * TASK-020 renders the conversation inside a scrollbox but does not implement
   * sticky/edge behavior yet.
   */
  scrollRef?: Ref<ScrollBoxRenderable>;
};

export function ConversationView({
  state,
  tokens,
  layout,
  scrollRef,
}: ConversationViewProps) {
  return (
    <box
      id={CONVERSATION_ID}
      flexDirection="column"
      flexGrow={1}
      flexShrink={1}
      width="100%"
      overflow="hidden"
    >
      {state.messages.length === 0 ? (
        <WelcomeView state={state} tokens={tokens} layout={layout} />
      ) : (
        <scrollbox
          id={CONVERSATION_SCROLL_ID}
          ref={scrollRef}
          flexDirection="column"
          flexGrow={1}
          flexShrink={1}
          width="100%"
          scrollY={true}
          scrollX={false}
          paddingTop={layout.compact ? 0 : 1}
          paddingRight={layout.narrow ? 0 : 1}
        >
          {state.messages.map((message) => (
            <MessageItem key={message.id} message={message} tokens={tokens} />
          ))}
        </scrollbox>
      )}
    </box>
  );
}

export type ConversationProps = {
  state: AppState;
  /** Forwarded scrollbox ref for TASK-025 scroll behavior. */
  scrollRef?: Ref<ScrollBoxRenderable>;
};

export function Conversation({ state, scrollRef }: ConversationProps) {
  const { tokens } = useTheme();
  const dimensions = useTerminalDimensions();
  const layout = resolveResponsiveLayout(dimensions.width, dimensions.height);
  return (
    <ConversationView
      state={state}
      tokens={tokens}
      layout={layout}
      scrollRef={scrollRef}
    />
  );
}
