# TASK-002: Establish supported OpenTUI runtime toolchain and renderer smoke test

## Status
TODO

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
- [ ] Supported runtime version is installed/available and its exact version and
      invocation path are documented.
- [ ] A real OpenTUI renderer smoke check runs successfully and exits cleanly,
      or the task is honestly BLOCKED with evidence.
- [ ] `npx tsc --noEmit` and `npx vitest run` still pass.
- [ ] No default HashCode CLI entrypoint changes are made.

## Testing Requirements
- [ ] Run the runtime version command.
- [ ] Run the new OpenTUI renderer smoke check.
- [ ] Run `cd ui; npx tsc --noEmit` and `cd ui; npx vitest run`.
- [ ] Verify existing Python tests remain untouched/passing if Python files
      changed (normally none should change).

## Implementation Notes
Not started.

## Files Changed
None yet.

## Test Results
Not run yet.

## Remaining Issues
Pending implementation.

## Completion
- Status: TODO
- Completed date:
- Commit: none
