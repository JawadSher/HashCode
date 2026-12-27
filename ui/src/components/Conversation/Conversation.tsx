import { useEffect, useRef, useState, type Ref } from "react";
import type { ScrollBoxRenderable } from "@opentui/core";
import { useKeyboard, useTerminalDimensions } from "@opentui/react";
import { resolveResponsiveLayout, type ResponsiveLayout } from "../../app/layout";
import type { AppState } from "../../state";
import { useTheme } from "../../themes";
import type { ThemeTokens } from "../../themes/tokens";
import { isAtBottom } from "../../hooks/useScroll";
import { WelcomeView } from "../Welcome";
import { MessageItem } from "../Messages";

export const CONVERSATION_ID = "conversation";
export const CONVERSATION_SCROLL_ID = "conversation-scroll";

export type ConversationViewProps = {
  state: AppState;
  tokens: ThemeTokens;
  layout: ResponsiveLayout;
  scrollRef?: Ref<ScrollBoxRenderable>;
  following?: boolean;
  onScrollToBottom?: () => void;
};

export function ConversationView({
  state,
  tokens,
  layout,
  scrollRef,
  following = true,
  onScrollToBottom,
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
          stickyScroll={true}
          stickyStart="bottom"
          paddingTop={layout.compact ? 0 : 1}
          paddingRight={layout.narrow ? 0 : 1}
        >
          {state.messages.map((message) => (
            <MessageItem key={message.id} message={message} tokens={tokens} />
          ))}
        </scrollbox>
      )}
      {!following && state.messages.length > 0 ? (
        <text
          id="conversation-follow-indicator"
          fg={tokens.accent}
          wrapMode="none"
          truncate
          width="100%"
        >
          ↓ New/unseen messages · press End to follow
        </text>
      ) : null}
      {!following ? (
        <box
          id="conversation-scroll-bottom"
          width="100%"
          flexShrink={0}
          onMouseDown={onScrollToBottom}
        />
      ) : null}
    </box>
  );
}

export type ConversationProps = {
  state: AppState;
  scrollRef?: Ref<ScrollBoxRenderable>;
  active?: boolean;
};

export function Conversation({ state, scrollRef, active = true }: ConversationProps) {
  const { tokens } = useTheme();
  const dimensions = useTerminalDimensions();
  const layout = resolveResponsiveLayout(dimensions.width, dimensions.height);
  const internalRef = useRef<ScrollBoxRenderable | null>(null);
  const followingRef = useRef(true);
  const [following, setFollowing] = useState(true);
  const messageFingerprint = state.messages
    .map((message) => `${message.id}:${message.text}:${message.streaming ?? false}`)
    .join("\u0000");

  const assignScrollRef = (node: ScrollBoxRenderable | null) => {
    internalRef.current = node;
    if (scrollRef !== undefined) {
      if (typeof scrollRef === "function") scrollRef(node);
      else if (typeof scrollRef === "object" && scrollRef !== null) {
        (scrollRef as { current: ScrollBoxRenderable | null }).current = node;
      }
    }
  };

  useEffect(() => {
    if (!followingRef.current) return;
    const scrollbox = internalRef.current;
    if (scrollbox !== null) {
      scrollbox.afterLayout(() => scrollbox.scrollTo(Infinity));
    }
  }, [messageFingerprint, dimensions.width, dimensions.height]);

  useKeyboard((event) => {
    if (!active) return;
    const scrollbox = internalRef.current;
    if (scrollbox === null) return;
    const position = {
      offset: scrollbox.scrollTop,
      viewportSize: scrollbox.viewport.height,
      contentSize: scrollbox.scrollHeight,
    };
    if (event.name === "pageup") {
      event.preventDefault();
      followingRef.current = false;
      setFollowing(false);
      scrollbox.scrollBy({ x: 0, y: -Math.max(1, position.viewportSize) }, "absolute");
    } else if (event.name === "pagedown") {
      event.preventDefault();
      scrollbox.scrollBy({ x: 0, y: Math.max(1, position.viewportSize) }, "absolute");
      const atBottom = isAtBottom(position);
      if (atBottom) {
        followingRef.current = true;
        setFollowing(true);
      }
    } else if (event.name === "home") {
      event.preventDefault();
      followingRef.current = false;
      setFollowing(false);
      scrollbox.scrollTo(0);
    } else if (event.name === "end") {
      event.preventDefault();
      followingRef.current = true;
      setFollowing(true);
      scrollbox.scrollTo(Infinity);
    } else if (event.name === "up") {
      followingRef.current = false;
      setFollowing(false);
    } else if (event.name === "down" && isAtBottom(position)) {
      followingRef.current = true;
      setFollowing(true);
    }
  });

  const scrollToBottom = () => {
    followingRef.current = true;
    setFollowing(true);
    internalRef.current?.scrollTo(Infinity);
  };

  return (
    <ConversationView
      state={state}
      tokens={tokens}
      layout={layout}
      scrollRef={assignScrollRef}
      following={following}
      onScrollToBottom={scrollToBottom}
    />
  );
}
