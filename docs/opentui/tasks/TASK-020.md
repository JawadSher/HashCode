# TASK-020: Build conversation view and message components

## Status
DONE

## Objective
Implement the scrollable conversation region and message components for user,
assistant (including streaming), tool/error, and final report messages, rendered
from real application state.

## Dependencies
- TASK-017 and TASK-019 (DONE).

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
- `ui/src/utils/formatting.ts`
- `ui/src/app/*`, `ui/src/state.ts`, `ui/src/themes/*`
- `ui/scripts/smoke-conversation.tsx`
- Tests

## Implementation Requirements
- Treat message content as display data; never execute markup/HTML or shell-like
  interpolation.
- Keep formatting functions pure and unit-testable.
- Stream updates update the existing assistant message by ID rather than
  re-creating duplicates; preserve scroll behavior hooks for TASK-025.
- No hardcoded conversation content in production components.

## Acceptance Criteria
- [x] Conversation and message components render all required message variants
      from `AppState` with stable keys and theme tokens.
- [x] Assistant formatting and streaming display work with incremental deltas.
- [x] Long content/wrapping behaves safely on narrow widths.
- [x] Tests cover empty state, each message role, streaming updates, formatting,
      and long content; typecheck/tests pass.

## Testing Requirements
- [x] Add unit/render tests for formatting helpers and message components.
- [x] Run `cd ui; npx tsc --noEmit` and the UI test suite.

## Implementation Notes
- Inspected installed OpenTUI 0.9.19 React/core types before coding; used the
  `scrollbox` intrinsic (`scrollY`, `scrollX`, `flexGrow`, `flexShrink`,
  `paddingTop`, `paddingRight`, `ref`) and supported `box`/`text`/`span` props.
- Added pure `ui/src/utils/formatting.ts`:
  - `parseInlineFormatting` handles inline code and `**strong**`; unmatched
    markers and script/HTML-like text stay literal display data.
  - `parseFormattedContent` handles paragraphs, headings, unordered and ordered
    lists (including indented continuations), fenced code blocks with optional
    language, unclosed fences, CRLF normalization, and empty input.
  - `splitToolMessage` splits the tool title line from detail output.
  - No HTML execution, link evaluation, shell interpolation, or markup
    injection is performed.
- Extended frontend state:
  - `MessageRole` now includes `"final_report"`; `Message` supports optional
    `details` and `success` fields.
  - `applyEvent` stores `final_report` events as messages while keeping the
    stable-ID `appendOnce` behavior; assistant deltas continue updating the
    existing assistant message by ID.
- Added `ui/src/components/Messages/`:
  - `UserMessage`: themed left-rail user bubble with label and wrapped text.
  - `AssistantMessage`: basic safe block rendering with inline code/strong
    spans, lists, code blocks using `wrapMode="char"` and theme panel/border;
    streaming header label/cursor, trailing cursor on the last block, and
    waiting/empty states.
  - `ErrorMessage`: themed error rail and text with an empty-text fallback.
  - `ToolMessage`: themed tool rail with title/detail presentation.
  - `FinalReportMessage`: success/failure status rail, summary, and optional
    details using success/error tokens.
  - `MessageItem`: exhaustive role dispatcher.
- Added `ui/src/components/Conversation/`:
  - `ConversationView` renders `WelcomeView` when `messages` is empty; otherwise
    renders a vertical `scrollbox` (`id="conversation-scroll"`) with keyed
    `<MessageItem key={message.id} ...>` children and compact/narrow padding.
  - `Conversation` wires `useTheme()` + `useTerminalDimensions()` and exposes an
    optional `scrollRef`/stable scrollbox ID for TASK-025 scroll behavior. No
    auto-stick or resize edge behavior was added here.
- Updated `ui/src/app/App.tsx` to supply `<Conversation state={state} />` as the
  shell conversation region; its empty state preserves the existing welcome
  screen.
- Added `ui/src/test-utils/tree.ts` pure React-tree inspection helpers for the
  new Vitest tests.
- Added `ui/scripts/smoke-conversation.tsx` (`npm run smoke:conversation`) to
  render the real `App` through OpenTUI's test renderer, assert all message
  variants in a wide captured frame, and verify a narrow/compact streaming frame
  keeps the cursor and never overflows 40 columns.

## Files Changed
- `ui/src/utils/formatting.ts` (new)
- `ui/src/utils/formatting.test.ts` (new)
- `ui/src/components/Messages/AssistantMessage.tsx` (new)
- `ui/src/components/Messages/ErrorMessage.tsx` (new)
- `ui/src/components/Messages/FinalReportMessage.tsx` (new)
- `ui/src/components/Messages/MessageItem.tsx` (new)
- `ui/src/components/Messages/ToolMessage.tsx` (new)
- `ui/src/components/Messages/UserMessage.tsx` (new)
- `ui/src/components/Messages/index.ts` (new)
- `ui/src/components/Messages/types.ts` (new)
- `ui/src/components/Messages/messages.test.tsx` (new)
- `ui/src/components/Conversation/Conversation.tsx` (new)
- `ui/src/components/Conversation/conversation.test.tsx` (new)
- `ui/src/components/Conversation/index.ts` (new)
- `ui/src/components/index.ts`
- `ui/src/app/App.tsx`
- `ui/src/state.ts`
- `ui/src/state.test.ts`
- `ui/src/test-utils/tree.ts` (new)
- `ui/scripts/smoke-conversation.tsx` (new)
- `ui/package.json`
- `docs/opentui/tasks/TASK-020.md`
- `docs/opentui/TASK_BOARD.md`
- `docs/opentui/CURRENT_TASK.md`

## Test Results
- `cd ui && npm run typecheck` (`tsc --noEmit`): PASS
- `cd ui && npm test` (`vitest run`): PASS — 7 test files, 62 tests
  - `src/protocol.test.ts`: 14 passed
  - `src/state.test.ts`: 4 passed
  - `src/themes/themes.test.ts`: 9 passed
  - `src/app/app-shell.test.ts`: 11 passed
  - `src/utils/formatting.test.ts`: 9 passed
  - `src/components/Messages/messages.test.tsx`: 11 passed
  - `src/components/Conversation/conversation.test.tsx`: 4 passed
- `cd ui && npx bun@1.5.0 scripts/smoke-conversation.tsx`: PASS —
  `OpenTUI conversation smoke PASS`
- `cd ui && npx bun@1.5.0 scripts/smoke-shell.tsx`: PASS —
  `OpenTUI shell smoke PASS`
- `cd ui && npx bun@1.5.0 scripts/smoke-renderer.tsx`: PASS —
  `OpenTUI renderer smoke PASS`
- No Python backend files were changed by this task.

## Remaining Issues
None for TASK-020. TASK-021+ require separate authorization. TASK-025 owns
auto-stick/scrolling behavior and can use the stable `conversation-scroll` ID
and forwarded `scrollRef` hook.

## Completion
- Status: DONE
- Completed date: 2026-12-27
- Commit: TASK-020 implementation commit
