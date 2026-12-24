# TASK-020: Build conversation view and message components

## Status
TODO

## Objective
Implement the scrollable conversation region and message components for user,
assistant (including streaming), tool/error, and final report messages, rendered
from real application state.

## Context
`main.tsx` currently maps a flat `messages` array to plain text. The required
conversation view needs distinct message presentations, Markdown-like formatting
for assistant responses, streaming indicators, empty state, and stable keyed
updates.

## Dependencies
- TASK-017 and TASK-019 must be DONE.

## Scope
### Included
- `Conversation` container using OpenTUI `scrollbox`/layout APIs with empty
  state and keyed message rendering.
- Message components: user bubble/rail, assistant response with basic safe
  formatting (paragraphs, inline code/code blocks, lists where practical),
  streaming cursor/indicator, error message, final report/task summary view,
  tool result presentation hook if needed.
- Render streaming deltas smoothly without flicker or duplicate messages.
- Respect theme tokens and wrapping on narrow terminals; long code/lines wrap
  safely.
- Tests for message variants, streaming updates, markdown formatting helpers,
  and empty state.

### Excluded
- Auto-scroll/resize edge behavior (TASK-025).
- Tool activity drawer/status bar (TASK-022).
- Composer/input (TASK-021) and backend wiring (TASK-026).
- Full Markdown parser dependency unless justified and verified; a small safe
  formatter is acceptable.

## Relevant Files
- `ui/src/components/Conversation/*`, `ui/src/components/Messages/*`
- New formatting utility `ui/src/utils/formatting.ts` if needed
- `ui/src/app/*`, `ui/src/state.ts`, `ui/src/themes/*`
- Tests

## Implementation Requirements
- Treat message content as display data; never execute markup/HTML or shell-like
  interpolation.
- Keep formatting functions pure and unit-testable.
- Stream updates update the existing assistant message by ID rather than
  re-creating duplicates; preserve scroll behavior hooks for TASK-025.
- No hardcoded conversation content in production components.

## Acceptance Criteria
- [ ] Conversation and message components render all required message variants
      from `AppState` with stable keys and theme tokens.
- [ ] Assistant formatting and streaming display work with incremental deltas.
- [ ] Long content/wrapping behaves safely on narrow widths.
- [ ] Tests cover empty state, each message role, streaming updates, formatting,
      and long content; typecheck/tests pass.

## Testing Requirements
- [ ] Add unit/render tests for formatting helpers and message components.
- [ ] Run `cd ui; npx tsc --noEmit` and the UI test suite.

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
