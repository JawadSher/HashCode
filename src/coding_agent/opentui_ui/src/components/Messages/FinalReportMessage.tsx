import type { MessageViewProps } from "./types";

export const FINAL_REPORT_LABEL = "Final report";
export const FINAL_REPORT_SUCCESS_STATUS = "Completed";
export const FINAL_REPORT_FAILURE_STATUS = "Needs attention";

export function FinalReportMessage({ message, tokens }: MessageViewProps) {
  const success = message.success !== false;
  const statusColor = success ? tokens.success : tokens.error;
  const statusLabel = success
    ? FINAL_REPORT_SUCCESS_STATUS
    : FINAL_REPORT_FAILURE_STATUS;

  return (
    <box
      id={`message-${message.id}`}
      flexDirection="column"
      flexShrink={0}
      marginBottom={1}
      paddingLeft={1}
      border={["left"]}
      borderColor={statusColor}
    >
      <text fg={statusColor} wrapMode="word">
        <strong>{FINAL_REPORT_LABEL}</strong>
        <span fg={tokens.muted}>{` · ${statusLabel}`}</span>
      </text>
      <text fg={tokens.text} wrapMode="word">
        {message.text}
      </text>
      {message.details ? (
        <text fg={tokens.secondary} wrapMode="word" marginTop={1}>
          {message.details}
        </text>
      ) : null}
    </box>
  );
}
