# TASK-021: Build message composer and keyboard interactions

## Status
DONE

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
- TASK-017 and TASK-019 (DONE).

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
- `ui/src/components/Composer/*`
- `ui/src/app/App.tsx`, `ui/src/app/AppShell.tsx`, `ui/src/state.ts`
- `ui/src/themes/*`
- OpenTUI input/textarea/key type definitions
- `ui/scripts/smoke-composer.tsx`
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
- [x] Composer supports multiline drafting, Enter submit, Shift+Enter newline,
      blank rejection, draft preservation, and Esc behavior.
- [x] Composer remains usable on narrow terminals and respects theme tokens.
- [x] Callbacks are invoked correctly and tested for key combinations and state
      transitions.
- [x] Component render/behavior tests and typecheck pass.

## Testing Requirements
- [x] Add tests for keyboard handling and composer submission/draft behavior
      with OpenTUI test utilities or pure handler tests where appropriate.
- [x] Run `cd ui; npx tsc --noEmit` and UI tests.

## Implementation Notes
- Inspected installed OpenTUI 0.9.19 before implementation: React supports
  `textarea` `initialValue`, `focused`, `onContentChange`, `onKeyDown`;
  `TextareaRenderable` exposes `plainText`, `setText`, `insertText`, `submit`,
  `onSubmit`, `onContentChange`, key bindings, and key aliases.
- Added `ui/src/components/Composer/composer-utils.ts` with pure, testable
  helpers for key resolution (`resolveComposerKey`), draft validation
  (`validateComposerSubmission`), multiline row estimation, bounded max rows,
  composer height, hints, and blocked-state notices.
- Added `ui/src/components/Composer/Composer.tsx`:
  - `Composer` owns the draft as React state plus a synced `TextareaRenderable`
    ref; `setText` keeps the native buffer synchronized for programmatic
    changes while `onContentChange` updates state for typing/paste.
  - `ComposerView` is a pure view taking `draft`, `tokens`, and `layout`, so
    tests can inspect text, accessibility labels, bounds, and theme token use.
  - Enter (`return`/`enter`/`kpenter`) without modifiers submits trimmed,
    non-empty text and clears the draft; whitespace-only Enter is ignored.
  - Shift+Enter (and Ctrl/Alt+Meta+Enter and plain linefeed) inserts a newline
    without submitting; paste/newlines remain native textarea behavior.
  - Esc clears the draft and invokes `onCancel()` so the parent can cancel
    active work; Ctrl+P invokes the `onCommandPalette?()` placeholder for
    TASK-024 (wired to `App` prop without palette UI).
  - Ctrl+C and other unhandled keys are not prevented/swallowed; tests verify
    `resolveComposerKey` returns `null` for Ctrl+C.
  - Busy/disconnected policy is explicit: the draft remains editable and
    preserved, Enter is blocked (`blocked` action), and a warning notice states
    `draft preserved; submit paused` rather than dropping input. No queueing is
    performed by TASK-021.
  - Bounded growth: max rows default 6, capped at 3 in compact layouts and by
    terminal height/4; additional lines scroll within the textarea.
  - Footer shows discoverable key hints that shorten progressively on narrow
    terminals; all colors come from theme tokens.
- State: added `isAgentBusyStatus` in `ui/src/state.ts` (`thinking`,
  `responding`, `tool`, `approval` are busy) and wired `App` to pass derived
  busy state plus optional `composerDisabled` into `Composer`.
- `App.tsx` now mounts `Composer` in the shell composer slot with injected
  `onSubmit`, `onCancel`, `onCommandPalette` callbacks; no backend imports in
  the component.
- Added `ui/scripts/smoke-composer.tsx` (`npm run smoke:composer`) exercising
  the real OpenTUI renderer and key dispatch: typing, Enter submit/trim/clear,
  blank rejection, real Shift+Enter multiline submit, Esc clear/cancel, Ctrl+P
  hook, busy draft preservation and later submit, Ctrl+C non-interference,
  bounded multiline growth/scrolling, and narrow 40-column rendering.

## Files Changed
- `ui/src/components/Composer/Composer.tsx` (new)
- `ui/src/components/Composer/composer-utils.ts` (new)
- `ui/src/components/Composer/composer.test.tsx` (new)
- `ui/src/components/Composer/index.ts` (new)
- `ui/src/components/index.ts`
- `ui/src/app/App.tsx`
- `ui/src/app/AppShell.tsx`
- `ui/src/state.ts`
- `ui/src/state.test.ts`
- `ui/scripts/smoke-composer.tsx` (new)
- `ui/package.json`
- `docs/opentui/tasks/TASK-021.md`
- `docs/opentui/TASK_BOARD.md`
- `docs/opentui/CURRENT_TASK.md`

## Test Results
- `cd ui && npm run typecheck` (`tsc --noEmit`): PASS
- `cd ui && npm test` (`vitest run`): PASS — 8 test files, 77 tests
  - `src/components/Composer/composer.test.tsx`: 14 passed (new)
  - all TASK-020 and earlier tests preserved
- `cd ui && npx bun@1.5.0 scripts/smoke-composer.tsx`: PASS —
  `OpenTUI composer smoke PASS`
- Existing renderer smokes re-run: shell, conversation, renderer all PASS.
- No Python backend files were changed by this task.

## Remaining Issues
None for TASK-021. Slash-command palette UI remains TASK-024 (uses the
`onCommandPalette` hook); backend command wiring remains TASK-026; global
Ctrl+C handling remains app-level TASK-026.

## Completion
- Status: DONE
- Completed date: 2026-12-27
- Commit: TASK-021 implementation commit
