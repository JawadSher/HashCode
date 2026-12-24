# TASK-029: Perform Windows Terminal end-to-end validation of installed distribution

## Status
TODO

## Objective
Validate the complete installed HashCode flow in a real Windows Terminal under
the supported runtime and packaging from TASK-028, covering the complete UI,
backend bridge, real LangGraph/tool/approval/undo/session behavior, streaming,
resize, and clean exit, using a deterministic fake LLM when real API access is
unavailable.

## Context
Frontend unit tests and backend bridge tests do not prove the installed app
starts and interacts correctly through the actual CLI and terminal. This task is
the final evidence gate before switching the default entrypoint.

## Dependencies
- TASK-015, TASK-026, TASK-027, and TASK-028 must be DONE.

## Scope
### Included
- Build/install the distribution per TASK-028 into a clean temporary environment
  outside the source checkout; launch the OpenTUI path using the documented
  non-default launch method (or internal validation flag) so default CLI is not
  switched yet.
- Verify in Windows Terminal (or document exact environment constraints):
  startup/welcome render; prompt submission reaches Python; LangGraph executes;
  assistant streaming appears; tool execution appears; approval request is
  interactive and response reaches Python (including deletion confirmation);
  final response/report renders; slash commands, themes, mode, undo, sessions
  work; terminal resize and scrolling behave; Ctrl+C/cancel/shutdown exits with
  no leaked processes/terminal corruption.
- Use deterministic fake LLM / local project fixture when real Groq access is
  unavailable; verify audit `events.jsonl` remains independent and redacted.
- Record commands, environment/terminal version, transcripts/screenshots where
  possible, and any unresolved limitations.
- If a real installed Windows Terminal run is impossible in the environment,
  mark BLOCKED with exact evidence/commands and do not claim pass.

### Excluded
- Switching default `hashcode` entrypoint (TASK-030).
- Adding new features not needed to fix E2E blockers.

## Relevant Files
- Built wheel/installer from TASK-028 and frontend/backend runtime assets
- E2E test scripts/fixtures under tests or scripts
- `README.md`, `docs/opentui/ARCHITECTURE.md`, task tracking docs

## Implementation Requirements
- Do not claim end-to-end success based only on unit tests.
- Run the actual installed distribution, not a source checkout shortcut, for
  the core acceptance checks.
- Do not use real user API keys/secrets in logs; use temp config/fixture.
- Any bug found inside frontend/backend scope may be fixed only if necessary and
  documented; otherwise create follow-up task and record blocker.

## Acceptance Criteria
- [ ] Installed app launches in the stated Windows environment and passes the
      full interaction checklist above with recorded evidence.
- [ ] Fake-LLM E2E verifies real backend graph/permission/approval/undo/session
      paths and clean shutdown.
- [ ] No terminal corruption or orphaned backend/frontend processes after exit.
- [ ] Known Windows/ARM64/runtime limitations are documented accurately; no
      ARM64 support is claimed unless TASK-031 has passed on a genuine Windows
      ARM64 runner.
- [ ] Default CLI is still unchanged.

## Testing Requirements
- [ ] Execute the checklist using the actual installed distribution and record
      exact environment/commands/results.
- [ ] Re-run frontend/backend test suites used as supporting evidence.
- [ ] If blocked, record exact failing command/output and next action.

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
