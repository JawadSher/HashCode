import { describe, expect, it } from "vitest";
import { resolveResponsiveLayout } from "../../app/layout";
import type { ApprovalRequestState } from "../../state";
import { getThemeTokens } from "../../themes";
import { collectText, findById, requireElement } from "../../test-utils/tree";
import {
  APPROVAL_CHOICES_ID,
  APPROVAL_CONFIRM_INPUT_ID,
  APPROVAL_DETAILS_ID,
  APPROVAL_PANEL_ID,
  ApprovalPanelView,
  boundedLines,
} from "./ApprovalPanel";
import {
  approvalResponse,
  nextChoiceIndex,
  offeredChoices,
  resolveApprovalKey,
  validateDeletionConfirmation,
  type ApprovalKeyLike,
} from "./approval-utils";

const tokens = getThemeTokens("opencode");
const layout = resolveResponsiveLayout(100, 30);

function key(overrides: Partial<ApprovalKeyLike>): ApprovalKeyLike {
  return { name: "", ...overrides };
}

describe("approval utilities", () => {
  it("offers an explicit reject escape hatch and hides disallowed session choice", () => {
    expect(offeredChoices(["once", "reject"])).toEqual(["once", "reject"]);
    expect(offeredChoices(["once", "session"])).toEqual([
      "once",
      "session",
      "reject",
    ]);
  });

  it("cycles choices safely", () => {
    expect(nextChoiceIndex(["once", "reject"], 0, 1)).toBe(1);
    expect(nextChoiceIndex(["once", "reject"], 1, 1)).toBe(0);
    expect(nextChoiceIndex(["once", "reject"], 0, -1)).toBe(1);
  });

  it("maps plain approval keys and rejects modified/stray keys", () => {
    expect(
      resolveApprovalKey(key({ name: "return" }), {
        offered: ["once", "reject"],
        selectedIndex: 1,
        submitDisabled: false,
        resolved: false,
      }),
    ).toEqual({ type: "submit", choice: "reject" });
    expect(
      resolveApprovalKey(key({ name: "escape" }), {
        offered: ["once", "reject"],
        selectedIndex: 0,
        submitDisabled: false,
        resolved: false,
      }),
    ).toEqual({ type: "reject" });
    expect(
      resolveApprovalKey(key({ name: "return", ctrl: true }), {
        offered: ["once", "reject"],
        selectedIndex: 0,
        submitDisabled: false,
        resolved: false,
      }),
    ).toBeNull();
  });

  it("requires exact folder/project deletion text and accepts file yes/no", () => {
    expect(
      validateDeletionConfirmation("DELETE", { kind: "folder", expectedText: "DELETE" }),
    ).toBe(true);
    expect(
      validateDeletionConfirmation("delete", { kind: "folder", expectedText: "DELETE" }),
    ).toBe(false);
    expect(
      validateDeletionConfirmation("DELETE demo", {
        kind: "project",
        expectedText: "DELETE demo",
      }),
    ).toBe(true);
    expect(
      validateDeletionConfirmation("DELETE Demo", {
        kind: "project",
        expectedText: "DELETE demo",
      }),
    ).toBe(false);
    expect(
      validateDeletionConfirmation(" YES ", { kind: "file", expectedText: "yes" }),
    ).toBe(true);
  });

  it("builds correlated callback payloads only after challenge validation", () => {
    expect(
      approvalResponse(
        {
          id: "approval-1",
          deletionChallenge: { kind: "folder", expectedText: "DELETE" },
        },
        "once",
        "DELETE",
      ),
    ).toEqual({ id: "approval-1", choice: "once", confirmation: "DELETE" });
    expect(
      approvalResponse(
        {
          id: "approval-1",
          deletionChallenge: { kind: "folder", expectedText: "DELETE" },
        },
        "once",
        "delete",
      ),
    ).toBeNull();
    expect(approvalResponse({ id: "approval-1" }, "reject", "")).toEqual({
      id: "approval-1",
      choice: "reject",
    });
  });
});

describe("ApprovalPanelView", () => {
  it("renders request details, choices, preview/diff, and typed challenge", () => {
    const request: ApprovalRequestState = {
      id: "approval-1",
      prompt: "Delete project?",
      choices: ["once", "session", "reject"],
      stage: "delete_project",
      tool: "delete_path",
      target: "D:/demo",
      reason: "Project deletion is destructive",
      preview: "demo/",
      diff: "- old\n+ new",
      deletionChallenge: { kind: "project", expectedText: "DELETE demo" },
    };

    const panel = (
      <ApprovalPanelView
        request={request}
        tokens={tokens}
        layout={layout}
        selectedIndex={2}
        confirmation=""
      />
    );
    const text = collectText(panel);
    expect(text).toContain("Delete project?");
    expect(text).toContain("delete_project");
    expect(text).toContain("delete_path");
    expect(text).toContain("D:/demo");
    expect(text).toContain("Allow once");
    expect(text).toContain("Allow for session");
    expect(text).toContain("Reject");
    expect(requireElement(findById(panel, APPROVAL_PANEL_ID))).toBeTruthy();
    expect(requireElement(findById(panel, APPROVAL_DETAILS_ID))).toBeTruthy();
    expect(requireElement(findById(panel, APPROVAL_CHOICES_ID))).toBeTruthy();
    expect(
      requireElement(findById(panel, APPROVAL_CONFIRM_INPUT_ID)),
    ).toBeTruthy();
  });

  it("renders resolved status and bounds preview/diff lines", () => {
    const request: ApprovalRequestState = {
      id: "approval-1",
      prompt: "Allow?",
      choices: ["once", "reject"],
      resolved: { choice: "once", status: "approved", message: "Allowed" },
    };
    const panel = (
      <ApprovalPanelView
        request={request}
        tokens={tokens}
        layout={layout}
        selectedIndex={0}
        confirmation=""
      />
    );
    expect(collectText(panel)).toContain("Resolved: approved");
    expect(collectText(panel)).toContain("Allowed");
    expect(boundedLines("1\n2\n3", 2)).toEqual(["1", "2"]);
  });
});
