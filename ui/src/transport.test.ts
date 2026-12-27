import { describe, expect, it } from "vitest";

import { resolveBackendWorkingDirectory } from "./transport";

describe("resolveBackendWorkingDirectory", () => {
  it("prefers an explicit transport cwd", () => {
    expect(
      resolveBackendWorkingDirectory("D:/explicit", {
        HASHCODE_PROJECT_ROOT: "D:/launch-directory",
      }),
    ).toBe("D:/explicit");
  });

  it("uses the installed launch directory when no cwd override is supplied", () => {
    expect(
      resolveBackendWorkingDirectory(undefined, {
        HASHCODE_PROJECT_ROOT: "D:/launch-directory",
      }),
    ).toBe("D:/launch-directory");
  });

  it("keeps the existing inherited cwd behavior for source development", () => {
    expect(resolveBackendWorkingDirectory(undefined, {})).toBeUndefined();
  });
});
