# TASK-002: Establish supported OpenTUI runtime toolchain and renderer smoke test

## Status
DONE

## Objective
Provision or identify a supported OpenTUI 0.9.19 runtime on the development
machine, make it reproducible from the repository, and add a real renderer
smoke test that can be run by later frontend tasks.

## Context
The local baseline is Node v20.19.6 with no Bun. `@opentui/core` 0.9.19 declares
`engines.bun >=1.3.14` and `engines.node >=26.4.0`; pure Vitest tests run but no
actual renderer has been executed. Frontend implementation tasks need a
supported runtime for OpenTUI rendering tests and smoke checks.

## Dependencies
- TASK-001 (audit and runtime baseline) must be DONE.

## Scope
### Included
- Inspect installed OpenTUI 0.9.19 APIs and testing utilities before use.
- Choose the supported runtime strategy for development/tests (Bun >= 1.3.14 or
  Node >= 26.4.0), preferably a pinned, repository-local or per-user setup that
  does not assume end users have a global Bun install.
- Add or document exact setup/run scripts and a smoke check that starts the
  actual OpenTUI renderer (or official testing renderer) and exits cleanly.
- Update `docs/opentui/ARCHITECTURE.md` and `AUDIT.md` runtime facts.

### Excluded
- Bundling the runtime into the Python wheel/installer (TASK-028).
- Switching the default `hashcode` entrypoint (TASK-030).
- Building full UI components (TASK-019+).

## Relevant Files
- `ui/package.json`, `ui/package-lock.json`, `ui/tsconfig.json`
- `ui/src/main.tsx`, `ui/src/*`
- `@opentui/core` and `@opentui/react` installed package files/types
- `docs/opentui/ARCHITECTURE.md`, `docs/opentui/AUDIT.md`

## Implementation Requirements
- Verify actual supported versions from the installed packages, not from memory.
- Keep existing Node 20 `npx tsc --noEmit` and pure Vitest reducer tests passing.
- Add a real renderer smoke path (script or test) using documented 0.9.19 APIs;
  it must not depend on a live TTY if official headless/test rendering exists.
- If a supported runtime cannot be obtained in the environment, do not fake
  success: record the exact blocker, attempted commands, and next action, and
  mark the task BLOCKED if verification is impossible.

## Acceptance Criteria
- [x] Supported runtime version is installed/available and its exact version and
      invocation path are documented.
- [x] A real OpenTUI renderer smoke check runs successfully and exits cleanly,
      or the task is honestly BLOCKED with evidence.
- [x] `npx tsc --noEmit` and `npx vitest run` still pass.
- [x] No default HashCode CLI entrypoint changes are made.

## Testing Requirements
- [x] Run the runtime version command.
- [x] Run the new OpenTUI renderer smoke check.
- [x] Run `cd ui; npx tsc --noEmit` and `cd ui; npx vitest run`.
- [x] Verify existing Python tests remain untouched/passing if Python files
      changed (normally none should change). No Python files changed.

## Implementation Notes
- Inspected installed `@opentui/core` 0.9.19 testing exports
  (`@opentui/core/testing`: `createTestRenderer`, `TestRendererSetup`) and
  `@opentui/react/test-utils` (`testRender`, wraps `createTestRenderer`, mounts
  React root with `act()`, returns `captureCharFrame`, `renderOnce`, `dispose`).
- Added `ui/scripts/ensure-bun.ps1`: pinned Bun `1.5.0`; downloads official
  GitHub release asset for Windows X64 or Arm64, verifies SHA256 from
  `SHASUMS256.txt`, extracts to
  `%LOCALAPPDATA%\hashcode-dev-tools\bun-1.5.0` (overridable via
  `HASHCODE_BUN_HOME`), verifies `bun --version` equals `1.5.0`, prints the
  absolute `bun.exe` path. Re-running uses the existing verified binary.
- On this Windows 11 x64 host the script installed
  `C:\Users\jawad\AppData\Local\hashcode-dev-tools\bun-1.5.0\bun.exe`
  (download size 81,664,439 bytes; SHA256 matched release checksum).
- Added `ui/scripts/smoke-renderer.tsx`: uses `testRender(<SmokeApp />, { width:
  60, height: 6 })`, awaits `renderOnce()`, asserts `captureCharFrame()`
  contains expected title and `ready`, logs the frame, calls `dispose()` in
  `finally` to destroy renderer and exit cleanly. No TTY required.
- Added `ui/package.json` script `"smoke": "bun scripts/smoke-renderer.tsx"`.
- Updated `ui/tsconfig.json` `include` to also typecheck `scripts/**/*.ts(x)`.
- Documented runtime facts in `docs/opentui/AUDIT.md` and
  `docs/opentui/ARCHITECTURE.md`.
- No Python files or default CLI launch paths were changed.

## Files Changed
- `ui/scripts/ensure-bun.ps1` (new)
- `ui/scripts/smoke-renderer.tsx` (new)
- `ui/package.json` (added `smoke` script)
- `ui/tsconfig.json` (include `scripts/`)
- `docs/opentui/AUDIT.md`, `docs/opentui/ARCHITECTURE.md` (runtime facts)
- `docs/opentui/tasks/TASK-002.md`, `docs/opentui/TASK_BOARD.md`,
  `docs/opentui/CURRENT_TASK.md`, `docs/opentui/PROGRESS_LOG.md`

## Test Results
- `ui\scripts\ensure-bun.ps1` -> `C:\Users\jawad\AppData\Local\hashcode-dev-tools\bun-1.5.0\bun.exe`
- `bun --version` -> `1.5.0` (meets `@opentui/core` 0.9.19 engine requirement
  `bun >=1.3.14`).
- `cd ui; bun run smoke` -> `OpenTUI renderer smoke PASS`, rendered frame
  contained `HashCode OpenTUI renderer smoke` and `ready`, exit 0.
- `cd ui; npx tsc --noEmit` -> exit 0, no diagnostics.
- `cd ui; npx vitest run` -> 1 file passed, 3 tests passed (Vitest 4.1.12),
  exit 0.
- Python suite not re-run in TASK-002 because no Python files changed; TASK-001
  baseline was 527 tests OK (skipped=2).

## Remaining Issues
- Windows ARM64 renderer execution is not verified on this x64 host; the
  bootstrap script contains ARM64 asset metadata and the docs require Bun
  >=1.4 for ARM64 native Core (pinned Bun 1.5.0 satisfies that), but execution
  evidence is still required on ARM64 hardware before claiming support.
- Runtime is a developer per-user install; bundling a supported runtime and
  native assets into the Python wheel/installer remains TASK-028.
- Installed-distribution Windows Terminal E2E remains TASK-029; default CLI
  switch remains TASK-030.

## Completion
- Status: DONE
- Completed date: 2026-12-24
- Commit: none
