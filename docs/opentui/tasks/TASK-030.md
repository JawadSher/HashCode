# TASK-030: Switch default `hashcode` interactive entrypoint to OpenTUI

## Status
TODO

## Objective
After all integration, frontend, backend, packaging, and Windows validation
criteria pass, switch the no-argument interactive `hashcode` launch to the
OpenTUI application while preserving setup, update, uninstall, version, and
session CLI flags.

## Context
The final acceptance requires HashCode to launch using OpenTUI with the old
Rich interactive interface no longer used by the normal interactive launch.
`UI_UPGRADE.md` forbids switching early; TASK-029 is the required gate.

## Dependencies
- TASK-029 must be DONE.

## Scope
### Included
- Update `cli.main`/interactive launcher to start the installed OpenTUI
  frontend/backend bridge for no-command invocation with supported
  session/new-session behavior; remove Rich interactive path from normal launch.
- Preserve `--version`, `--session`, `--new-session`, `--list-sessions`,
  `--delete-session`, and `setup`/`update`/`uninstall` semantics and exit codes.
- Ensure failure when runtime/frontend assets are missing is a clear actionable
  error (not silent fallback to legacy UI unless explicitly authorized/documented).
- Update tests, docs, and final acceptance report; run full Python and frontend
  suites plus installed smoke validation.
- Confirm no dead mock/demo path, no stdout contamination, no security/approval
  regression, and old Rich UI not invoked by normal launch.

### Excluded
- New feature work beyond launch integration and necessary fixes.
- Unverified Windows ARM64 support claims; genuine ARM64 renderer verification
  is tracked in TASK-031.

## Relevant Files
- `src/coding_agent/cli.py`, launcher helper from TASK-028
- `pyproject.toml`, installer/distribution files if launch metadata changes
- CLI tests, E2E validation docs, `README.md`, `docs/opentui/*`

## Implementation Requirements
- Only switch after TASK-029 evidence exists and all dependencies are DONE.
- Keep legacy modules/tests intact where they support older tests, but normal
  no-arg interactive launch must use the OpenTUI app.
- Preserve session flags: validate IDs, pass/resume session behavior, keep
  list/delete working without starting the UI.
- Do not bypass permission/approval or hide backend failures; propagate clear
  errors and exit codes.

## Acceptance Criteria
- [ ] Running `hashcode` with no command starts the OpenTUI application in the
      supported installed environment and can complete a real backend turn.
- [ ] Legacy Rich interactive interface is no longer used by the normal
      interactive launch.
- [ ] `--version`, session flags, `setup`, `update`, and `uninstall` work and
      are tested.
- [ ] Full Python/frontend tests and installed Windows validation pass with
      recorded results; unresolved limitations documented.
- [ ] Final acceptance report answers all required items in `UI_UPGRADE.md`.

## Testing Requirements
- [ ] Run full Python suite, full frontend suite, and installed CLI smoke tests
      including setup/update/uninstall/session flag regressions.
- [ ] Verify no-argument launch reaches OpenTUI and exits cleanly in installed
      environment.
- [ ] Record exact commands/results and any environment limitations.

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
