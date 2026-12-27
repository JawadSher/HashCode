import type { CommandResult } from "../../state";
import { useTheme } from "../../themes";
import type { ThemeTokens } from "../../themes/tokens";

export function CommandFeedbackView({
  results,
  tokens,
}: {
  results: readonly CommandResult[];
  tokens: ThemeTokens;
}) {
  const latest = results[results.length - 1];
  if (latest === undefined) return null;
  const text = latest.success
    ? latest.output ?? latest.error ?? `/${latest.name} completed`
    : latest.error ?? `/${latest.name} failed`;
  return (
    <box
      id="command-feedback"
      flexDirection="column"
      width="100%"
      flexShrink={0}
      paddingLeft={1}
      paddingRight={1}
    >
      <text fg={latest.success ? tokens.success : tokens.error} wrapMode="word" width="100%">
        {text}
      </text>
    </box>
  );
}

export function CommandFeedback({ results }: { results: readonly CommandResult[] }) {
  const { tokens } = useTheme();
  return <CommandFeedbackView results={results} tokens={tokens} />;
}
