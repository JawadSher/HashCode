import { describe, expect, it } from "vitest";
import { collectText, findById, requireElement } from "../../test-utils/tree";
import { getThemeTokens } from "../../themes";
import { SESSION_MANAGER_ID, SessionManagerView } from "./SessionManager";

describe("SessionManagerView", () => {
  it("renders active sessions and metadata", () => {
    const panel = (
      <SessionManagerView
        sessions={[
          { id: "s1", active: true, title: "HashCode", cwd: "D:/demo" },
          { id: "s2", title: "Other" },
        ]}
        activeSessionId="s1"
        loading={false}
        selectedIndex={0}
        tokens={getThemeTokens("opencode")}
      />
    );
    expect(requireElement(findById(panel, SESSION_MANAGER_ID))).toBeTruthy();
    expect(collectText(panel)).toContain("s1");
    expect(collectText(panel)).toContain("HashCode");
    expect(collectText(panel)).toContain("Enter resume");
  });

  it("renders loading empty error and delete confirmation states", () => {
    const loading = (
      <SessionManagerView
        sessions={[]}
        activeSessionId=""
        loading
        selectedIndex={0}
        tokens={getThemeTokens("opencode")}
      />
    );
    expect(collectText(loading)).toContain("Loading sessions");

    const empty = (
      <SessionManagerView
        sessions={[]}
        activeSessionId=""
        loading={false}
        selectedIndex={0}
        tokens={getThemeTokens("opencode")}
      />
    );
    expect(collectText(empty)).toContain("No sessions");

    const error = (
      <SessionManagerView
        sessions={[]}
        activeSessionId=""
        loading={false}
        error="session store unavailable"
        selectedIndex={0}
        tokens={getThemeTokens("opencode")}
      />
    );
    expect(collectText(error)).toContain("session store unavailable");

    const confirming = (
      <SessionManagerView
        sessions={[{ id: "s1" }]}
        activeSessionId=""
        loading={false}
        selectedIndex={0}
        deleteConfirmationId="s1"
        tokens={getThemeTokens("opencode")}
      />
    );
    expect(collectText(confirming)).toContain("press Delete again");
  });
});
