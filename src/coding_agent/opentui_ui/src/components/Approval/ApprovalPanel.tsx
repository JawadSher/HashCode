import { useCallback, useEffect, useMemo, useState } from "react";
import { useKeyboard, useTerminalDimensions } from "@opentui/react";
import type { KeyEvent } from "@opentui/core";
import type { ApprovalChoice } from "../../protocol";
import { resolveResponsiveLayout, type ResponsiveLayout } from "../../app/layout";
import type { ApprovalRequestState } from "../../state";
import { useTheme } from "../../themes";
import type { ThemeTokens } from "../../themes/tokens";
import { truncateDisplayText } from "../../utils/display";
import {
  approvalChoiceLabel,
  approvalResponse,
  deletionChallengeHint,
  isDeletionApproval,
  nextChoiceIndex,
  offeredChoices,
  resolveApprovalKey,
  riskFromStage,
  validateDeletionConfirmation,
} from "./approval-utils";

export const APPROVAL_PANEL_ID = "approval-panel";
export const APPROVAL_PROMPT_ID = "approval-prompt";
export const APPROVAL_DETAILS_ID = "approval-details";
export const APPROVAL_DIFF_ID = "approval-diff";
export const APPROVAL_PREVIEW_ID = "approval-preview";
export const APPROVAL_CHOICES_ID = "approval-choices";
export const APPROVAL_CONFIRM_INPUT_ID = "approval-confirm-input";
export const APPROVAL_HINT_ID = "approval-hint";
export const APPROVAL_STATUS_ID = "approval-status";

export const MAX_DIFF_LINES = 40;
export const MAX_PREVIEW_LINES = 20;

export function approvalChoiceItemId(choice: string): string {
  return `approval-choice-${choice}`;
}

/** Split bounded text into safe display lines (never raw markup execution). */
export function boundedLines(
  text: string | undefined,
  maxLines: number,
): string[] {
  if (text === undefined) return [];
  const lines = text.split(/\r\n|\r|\n/).slice(0, maxLines);
  return lines.map((line) => truncateDisplayText(line, 400));
}

/** One diff line colored by its leading marker using theme tokens. */
export function DiffLine({
  line,
  tokens,
}: {
  line: string;
  tokens: ThemeTokens;
}) {
  if (line.startsWith("+")) {
    return (
      <text fg={tokens.diffAdd} wrapMode="none" truncate width="100%">
        {line}
      </text>
    );
  }
  if (line.startsWith("-")) {
    return (
      <text fg={tokens.diffRemove} wrapMode="none" truncate width="100%">
        {line}
      </text>
    );
  }
  return (
    <text fg={tokens.secondary} wrapMode="none" truncate width="100%">
      {line}
    </text>
  );
}

export type ApprovalPanelViewProps = {
  request: ApprovalRequestState;
  tokens: ThemeTokens;
  layout: ResponsiveLayout;
  selectedIndex: number;
  confirmation: string;
  focused?: boolean;
  onConfirmChange?: (text: string) => void;
};

export function ApprovalPanelView({
  request,
  tokens,
  layout,
  selectedIndex,
  confirmation,
  focused = true,
  onConfirmChange,
}: ApprovalPanelViewProps) {
  const offered = offeredChoices(request.choices);
  const deletion = isDeletionApproval(request);
  const challenge = request.deletionChallenge;
  const risk = riskFromStage(request.stage);
  const riskColor = risk === "danger" ? tokens.error : tokens.warning;
  const resolvedRequest = request.resolved;
  const resolved = resolvedRequest !== undefined;
  const confirmationValid =
    challenge === undefined || validateDeletionConfirmation(confirmation, challenge);
  const submitDisabled = resolved || (deletion && !confirmationValid);
  const hint = deletionChallengeHint(challenge);

  const diffLines = boundedLines(
    request.diff,
    layout.compact ? 12 : MAX_DIFF_LINES,
  );
  const previewLines = layout.compact
    ? []
    : boundedLines(request.preview, MAX_PREVIEW_LINES);
  const stage = request.stage === undefined ? null : truncateDisplayText(request.stage, 40);
  const tool = request.tool === undefined ? null : truncateDisplayText(request.tool, 40);
  const target = request.target === undefined ? null : truncateDisplayText(request.target, 120);
  const reason = request.reason === undefined ? null : truncateDisplayText(request.reason, 200);

  return (
    <box
      id={APPROVAL_PANEL_ID}
      flexDirection="column"
      width="100%"
      flexShrink={0}
      backgroundColor={tokens.panel}
      border={["top"]}
      borderStyle="single"
      borderColor={riskColor}
      paddingLeft={1}
      paddingRight={1}
    >
      <text id={APPROVAL_PROMPT_ID} fg={tokens.text} wrapMode="word" width="100%">
        {risk === "danger" ? "⚠ " : "! "}
        {truncateDisplayText(request.prompt, 200)}
      </text>
      <box id={APPROVAL_DETAILS_ID} flexDirection="column" width="100%" flexShrink={0}>
        <text wrapMode="none" truncate width="100%">
          {stage !== null ? <span fg={tokens.muted}>stage </span> : null}
          {stage !== null ? <span fg={tokens.secondary}>{stage}</span> : null}
          {tool !== null ? (
            <span fg={tokens.muted}> · tool </span>
          ) : null}
          {tool !== null ? <span fg={tokens.secondary}>{tool}</span> : null}
          {risk === "danger" ? (
            <span fg={tokens.error}> · danger</span>
          ) : (
            <span fg={tokens.warning}> · review required</span>
          )}
        </text>
        {target !== null ? (
          <text wrapMode="none" truncate width="100%">
            <span fg={tokens.muted}>target </span>
            <span fg={tokens.secondary}>{target}</span>
          </text>
        ) : null}
        {reason !== null ? (
          <text fg={tokens.secondary} wrapMode="word" width="100%">
            {reason}
          </text>
        ) : null}
      </box>
      {previewLines.length > 0 && layout.compact === false ? (
        <box id={APPROVAL_PREVIEW_ID} flexDirection="column" width="100%" flexShrink={0}>
          {previewLines.map((line, index) => (
            <text key={index} fg={tokens.muted} wrapMode="none" truncate width="100%">
              {line}
            </text>
          ))}
        </box>
      ) : null}
      {diffLines.length > 0 ? (
        <box id={APPROVAL_DIFF_ID} flexDirection="column" width="100%" flexShrink={0}>
          {diffLines.map((line, index) => (
            <DiffLine key={index} line={line} tokens={tokens} />
          ))}
        </box>
      ) : null}
      {challenge !== undefined ? (
        <box flexDirection="column" width="100%" flexShrink={0}>
          <text id={APPROVAL_HINT_ID} fg={tokens.warning} wrapMode="word" width="100%">
            {hint ?? "Type the exact confirmation required"}
          </text>
          <input
            id={APPROVAL_CONFIRM_INPUT_ID}
            value={confirmation}
            focused={focused && !resolved}
            width="100%"
            placeholder={
              challenge.kind === "file"
                ? "yes / no"
                : truncateDisplayText(challenge.expectedText, 60)
            }
            placeholderColor={tokens.muted}
            textColor={tokens.text}
            focusedTextColor={tokens.text}
            backgroundColor={tokens.panel}
            focusedBackgroundColor={tokens.panel}
            selectionBg={tokens.selection}
            selectionFg={tokens.text}
            cursorColor={tokens.focus}
            cursorStyle={{ style: "line", blinking: true }}
            onChange={onConfirmChange}
          />
          {confirmation.length > 0 && !confirmationValid ? (
            <text fg={tokens.error} wrapMode="word" width="100%">
              ✗ Confirmation does not match yet — submit stays disabled
            </text>
          ) : null}
        </box>
      ) : null}
      <box
        id={APPROVAL_CHOICES_ID}
        flexDirection="row"
        width="100%"
        flexShrink={0}
      >
        {offered.map((choice, index) => {
          const selected = index === selectedIndex && !resolved;
          const color = selected
            ? tokens.focus
            : choice === "reject"
              ? tokens.muted
              : tokens.secondary;
          const marker = selected ? "›" : " ";
          return (
            <text
              key={choice}
              id={approvalChoiceItemId(choice)}
              fg={color}
              wrapMode="none"
              flexShrink={0}
              marginLeft={index === 0 ? 0 : 2}
            >
              {marker} {approvalChoiceLabel(choice)}
              {selected ? " (default)" : ""}
            </text>
          );
        })}
      </box>
      {resolved ? (
        <text
          id={APPROVAL_STATUS_ID}
          fg={tokens.success}
          wrapMode="word"
          width="100%"
        >
          ✓ Resolved: {resolvedRequest.status}
          {resolvedRequest.message !== undefined
            ? ` — ${truncateDisplayText(resolvedRequest.message, 120)}`
            : ""}
        </text>
      ) : (
        <text fg={tokens.muted} wrapMode="none" truncate width="100%">
          ↑/↓ select · Tab next · Enter confirm · Esc reject
        </text>
      )}
    </box>
  );
}

export type ApprovalPanelProps = {
  request: ApprovalRequestState;
  /**
   * Correlated approval response callback (TASK-026 wires the transport).
   * Receives the request id, the explicit choice, and the typed confirmation
   * text for deletion challenges (undefined for non-matching/reject).
   */
  onRespond: (
    id: string,
    choice: ApprovalChoice,
    confirmation?: string,
  ) => void;
  /** Whether the panel owns keyboard focus (it defers when false). */
  active?: boolean;
  /** Initial index for the choice selector (tests). */
  initialSelectedIndex?: number;
  /** Controlled confirmation text (tests). */
  initialConfirmation?: string;
};

export function ApprovalPanel({
  request,
  onRespond,
  active = true,
  initialSelectedIndex,
  initialConfirmation = "",
}: ApprovalPanelProps) {
  const { tokens } = useTheme();
  const dimensions = useTerminalDimensions();
  const layout = useMemo(
    () => resolveResponsiveLayout(dimensions.width, dimensions.height),
    [dimensions.width, dimensions.height],
  );

  const offered = useMemo(
    () => offeredChoices(request.choices),
    [request.choices],
  );
  const resolved = request.resolved !== undefined;
  const defaultSelectedIndex = offered.findIndex((choice) => choice === "reject");
  const safeDefaultIndex =
    initialSelectedIndex ??
    (defaultSelectedIndex >= 0 ? defaultSelectedIndex : 0);
  const [selectedIndex, setSelectedIndex] = useState(safeDefaultIndex);
  const [confirmation, setConfirmation] = useState(initialConfirmation);

  // Never preselect a destructive approval: the component default is reject.
  // An explicit initial index is retained for deterministic tests/viewers.
  const safeIndex =
    offered.length === 0
      ? 0
      : Math.max(0, Math.min(selectedIndex, offered.length - 1));

  const submitChoice = useCallback(
    (choice: ApprovalChoice) => {
      const response = approvalResponse(request, choice, confirmation);
      if (response === null) return;
      onRespond(response.id, response.choice, response.confirmation);
    },
    [confirmation, onRespond, request],
  );

  const handleKey = useCallback(
    (event: KeyEvent) => {
      if (!active) return;
      const action = resolveApprovalKey(event, {
        offered,
        selectedIndex: safeIndex,
        submitDisabled:
          resolved ||
          (isDeletionApproval(request) &&
            (request.deletionChallenge === undefined ||
              !validateDeletionConfirmation(
                confirmation,
                request.deletionChallenge,
              ))),
        resolved,
      });
      if (action === null) return;
      switch (action.type) {
        case "previous_choice":
          event.preventDefault();
          setSelectedIndex(
            nextChoiceIndex(offered, safeIndex, -1),
          );
          return;
        case "next_choice":
          event.preventDefault();
          setSelectedIndex(nextChoiceIndex(offered, safeIndex, 1));
          return;
        case "submit":
          event.preventDefault();
          submitChoice(action.choice);
          return;
        case "reject":
          event.preventDefault();
          if (!resolved) onRespond(request.id, "reject", undefined);
          return;
        case "ignore":
          event.preventDefault();
          return;
      }
    },
    [
      active,
      confirmation,
      offered,
      onRespond,
      request.deletionChallenge,
      request.id,
      resolved,
      safeIndex,
      submitChoice,
    ],
  );

  useKeyboard(handleKey);

  // Clear the typed draft when the request changes or resolves.
  useEffect(() => {
    setConfirmation(initialConfirmation);
    setSelectedIndex(
      initialSelectedIndex ??
        (offered.findIndex((choice) => choice === "reject") >= 0
          ? offered.findIndex((choice) => choice === "reject")
          : 0),
    );
  }, [request.id, initialConfirmation, initialSelectedIndex, offered]);

  return (
    <ApprovalPanelView
      request={request}
      tokens={tokens}
      layout={layout}
      selectedIndex={safeIndex}
      confirmation={confirmation}
      focused={active}
      onConfirmChange={setConfirmation}
    />
  );
}
