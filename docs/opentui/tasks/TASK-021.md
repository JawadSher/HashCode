# TASK-021: Build message composer and keyboard interactions

## Status
TODO

## Objective
Implement the interactive composer with multiline editing, submission,
validation, draft preservation, and keyboard interactions using OpenTUI's
supported input APIs, with callbacks ready for backend command wiring.

## Context
The current `textarea` is uncontrolled and has no submit, newline, cancel, or
focus semantics. The composer is the primary user interaction and must match
existing HashCode capabilities (Enter send, Shift+Enter newline, Escape cancel
behavior, slash-command palette entry points).

## Dependencies
- TASK-017 and TASK-019 must be DONE.

## Scope
### Included
- Controlled composer component using OpenTUI 0.9.19 textarea/input/key APIs
  (inspect actual API first); multiline growth within bounded rows/height.
- Enter submits non-empty trimmed message; Shift+Enter inserts newline;
  submission clears draft appropriately; blank/whitespace-only input ignored.
- Draft preserved across unrelated parent rerenders and while agent is busy;
  submit behavior disabled/queued explicitly when not connected or busy
  (document chosen behavior; no silent message loss).
- Escape/Esc behavior for clearing/canceling draft per existing conventions,
  plus command completion hook/palette trigger placeholder for TASK-024.
- Footer hints and key handling discoverable; testable keyboard handler
  utilities if input events are hard to simulate.
- Tests for submit/newline/blank/draft preservation/cancel/disabled states.

### Excluded
- Slash-command execution/palette UI (TASK-024).
- Approval response keyboard UI (TASK-023).
- Sending over transport (use injected callbacks; wiring in TASK-026).
- Global Ctrl+C shutdown handling is wired in TASK-026 but component should not
  swallow it.

## Relevant Files
- New `ui/src/components/Composer/*`, `ui/src/hooks/useKeyboard.ts` (if useful)
- `ui/src/components/AppShell/*`, `ui/src/state.ts`, `ui/src/themes/*`
- OpenTUI input/textarea/key type definitions
- Tests

## Implementation Requirements
- Inspect installed OpenTUI API for textarea value/onInput/onSubmit/keyBindings
  or equivalent; avoid unsupported event props.
- Keep draft state local to composer or app as appropriate; no uncontrolled
  initialValue that silently diverges.
- Do not let modifiers trigger unintended submits; handle paste/newlines safely.
- Provide clear callback signatures (`onSubmit(text)`, `onCancel()`,
  `onCommandPalette?()`), no direct backend imports in component.

## Acceptance Criteria
- [ ] Composer supports multiline drafting, Enter submit, Shift+Enter newline,
      blank rejection, draft preservation, and Esc behavior.
- [ ] Composer remains usable on narrow terminals and respects theme tokens.
- [ ] Callbacks are invoked correctly and tested for key combinations and state
      transitions.
- [ ] Component render/behavior tests and typecheck pass.

## Testing Requirements
- [ ] Add tests for keyboard handling and composer submission/draft behavior
      with OpenTUI test utilities or pure handler tests where appropriate.
- [ ] Run `cd ui; npx tsc --noEmit` and UI tests.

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
